"""Runs scenes on the vector tile and compares.   python run.py <scene> [seeds=..] [rtl=1] [name=value for the bench or the scene]"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import refvec as F
import layers
import runs
import scenes
import units


def play(exe, sc, name="t", opts=None, env=None, timeout=900, keep=True):
    """-> (list of what is wrong, the numbers of the bench)"""
    d = build.WORK / "runs" / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    sc.write_file(d)
    a = [str(exe), f"dir={d}"] + [f"{k}={v}" for k, v in {**sc.z.options(), **(opts or {})}.items()]
    p = subprocess.run(a, capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=timeout)
    text = p.stdout + p.stderr
    m = re.search(r"^RESULT (.*)$", text, re.M)
    if not m: return [f"the bench ended with {p.returncode}: {text[-600:]}"], {}
    res = json.loads(m[1])
    res["text"] = text
    wrong = [f"{k}: {n} times; {(re.search(rf'^FAULT {k} (.*)$', text, re.M) or ['', ''])[1]}" for k, n in res["faults"].items()]
    try: wrong += F.check(sc, d)
    except Exception as e: wrong.append(f"the comparison failed: {type(e).__name__} {e} {traceback.format_exc()[-500:]}")
    res["standin"] = (re.search(r"standin errors (\w+)", text) or [None, None])[1]
    if not keep and not wrong: shutil.rmtree(d, ignore_errors=True)
    return wrong, res


near_the_end = lambda z, s: [65400, 65500, 65530][:z.clusters] if s % 2 else None                                          # counters that pass 65,535 on the way
SCENES = dict(
    moves=lambda z, s, o: scenes.moves(z, s, int(o.get("n", 128)), starts=near_the_end(z, s)),
    all=lambda z, s, o: scenes.moves(z, s, int(o.get("n", 128)), dirs=(0, 1, 2, 3), starts=near_the_end(z, s)),
    runs=lambda z, s, o: runs.runs(z, s, int(o.get("n", 18)), o.get("only"), not int(o.get("large", 0))),
    layers=lambda z, s, o: layers.layers(z, s, o.get("model", "demo_a"), int(o.get("waves", 1)), int(o.get("steps", 1)), int(o["few"]) if "few" in o else None),
    units=lambda z, s, o: units.units(z, s, int(o.get("n", 4)), int(o.get("size", 22))),
    wrong=lambda z, s, o: units.wrong(z, s, o.get("only")),
    killed=lambda z, s, o: units.killed(z, s, int(o.get("n", 12))),
    odd=lambda z, s, o: units.odd(z, s),
    norms=lambda z, s, o: scenes.norms(z, s, int(o.get("n", 30))),
)


def exe(o):
    if int(o.get("rtl", 0)): return build.rtl(bool(int(o.get("demo", 0))))
    return build.standin()


if __name__ == "__main__":
    o = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    names = [a for a in sys.argv[1:] if "=" not in a] or ["moves"]
    x = exe(o)
    bad = 0
    for n in names:
        for s in (range(int(o.get("seeds", 1))) if "seed" not in o else [int(o["seed"])]):
            z = F.Shape(demo=bool(int(o.get("demo", 0))), x=int(o.get("x", 1 + s % (2 if int(o.get("demo", 0)) else 8))), die=int(o.get("die", 0 if int(o.get("demo", 0)) else s % 2)))
            t = time.time()
            sc, opts = SCENES[n](z, s, o)
            t1 = time.time()
            wrong, res = play(x, sc, f"{n}_{s}", {**opts, "seed": s, **{k: v for k, v in o.items() if k not in ("seeds", "seed", "rtl", "n", "demo", "x", "die", "only", "large", "model", "waves", "steps", "few", "size")}})
            bad += bool(wrong)
            print(f"{n} seed {s}: {'ok' if not wrong else 'WRONG'}  {len(sc.eff)} records, {res.get('cycles')} cycles, {res.get('words_in')} words in, {res.get('words_out')} out, {res.get('packets')} packets, most open {res.get('most_open')}; scene {t1 - t:.1f} s, run {time.time() - t1:.1f} s", flush=True)
            for w in wrong[:12]: print("   ", w[:500])
    sys.exit(bool(bad))
