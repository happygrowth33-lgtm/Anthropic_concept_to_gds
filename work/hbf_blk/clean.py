"""Take the rows of older states of the files out of results/hbf_blk_tests.json (and _cover.json): python3 clean.py [write].
An old failure only goes when a run on today's files has the same test with the same seed and the same sizes, or bigger ones.
It finds its files beside itself (work/hbf_blk) and in the repository above."""
import os, fcntl, importlib.util, json, re, sys
from pathlib import Path
W = Path(__file__).resolve().parent; S = M = W.parents[1]        # the folder of this script, the repository
sys.path.insert(0, str(M / "tb/hbf_blk")); sys.dont_write_bytecode = True
arg, sys.argv = sys.argv[1:], ["run.py"]
text = (M / "tb/hbf_blk/run.py").read_text().split('if __name__ == "__main__"')[0]
g = {"__file__": str(M / "tb/hbf_blk/run.py"), "__name__": "runpy"}
exec(compile(text, "run.py", "exec"), g)
kind = lambda c: c.split("tb/hbf_blk/run.py ")[1].split()[0]
now = lambda c: g["digest"](g["sources"](kind(c)) + g["scripts"](kind(c)))
def seeds(c):
    m = re.search(r"SEED=(\d+)(?:-(\d+))?", c)
    return range(int(m[1]), int(m[2] or m[1]) + 1) if m else [1]
for name in ("hbf_blk_tests.json", "hbf_blk_cover.json"):
    with open(M / "results" / name, "r+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        rows = json.load(f)
        good = {c: r for c, r in rows.items() if kind(c) in g["SETS"] and r["sources"] == now(c)}
        old = {c: r for c, r in rows.items() if c not in good}
        assert not any(r["failed"] for r in good.values()), "a run on today's files has failed"
        n = 0
        for c, r in old.items():
            for x in r["failed"]:
                test, seed = x.rsplit(", seed ", 1)
                hit = [k for k in good if kind(k) == kind(c) and int(seed) in seeds(k) and k.split("PL_LG")[1] == c.split("PL_LG")[1]
                       and (not (m := re.search(r"CASE=(\S+)", k)) or re.search(m[1], test) or (test.startswith("stopped by") and re.search(m[1], "settings_at_any_moment")))]
                n += 1
                print(f"  old failure: {c.replace('python tb/hbf_blk/run.py ', '')}: {x} -> {'passed today in ' + hit[0].replace('python tb/hbf_blk/run.py ', '') if hit else 'NOT REPEATED'}")
                assert hit or "write" not in arg, "an old failure without a run of today"
        print(f"{name}: {len(rows)} rows, {len(good)} of today's files, {len(old)} older ones with {n} failures", "removed" if "write" in arg else "")
        if "write" in arg:
            f.seek(0); f.truncate(); f.write("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(good[k])}" for k in sorted(good)) + "\n}\n")
