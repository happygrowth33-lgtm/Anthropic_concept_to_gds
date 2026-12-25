"""Compares design choices for the chip on the 34 described models. Uses the formulas of the model study (perf2.py = perf.py with three more limits). Reads only, writes decide.txt by redirection."""
import math, sys
from pathlib import Path
sys.dont_write_bytecode = True
W = Path(__file__).resolve().parent
M = W.parent / "work_soc_models"
sys.path[:0] = [str(W), str(M)]
import modelfile as mf                                                  # noqa: E402
import perf2 as perf                                                    # noqa: E402

models = [m for m in (mf.load(f) for f in sorted((M / "models").glob("*.toml"))) if "moe" in m]
MIX = mf.STEPS["mix"]
STUDY = dict(rule="ring first", scans="best", streams=4, grain="pc", lanes=512, joined="best", rows8=16)
F = dict(STUDY, f8=2.5 * 88 / 90, lanes=384, tileb=224e3)               # 88 attention tiles, 24 vector clusters per die, ring links of 224 GB/s


def digits(m, fp4, fp8):
    """index rate for a model: fp4 if its keys have 4 bits, else fp8"""
    for L in m["layer"].values():
        if "index" in L:
            return fp4 if L["index"]["fmt"].startswith("fp4") else fp8
    return fp4


def run(m, ctx, hw, mix=0.5):
    hw = hw(m) if callable(hw) else hw
    mf.STEPS["mix"] = MIX * mix
    n = max(1, min(128, perf.plan(m, 1, ctx, hw)["max_requests"]))
    r = perf.plan(m, n, ctx, hw)
    mf.STEPS["mix"] = MIX
    return r


def table(variants, ref, ctxs=(8000, 32000, 114400, 294000), show=4):
    base = {}
    for ctx in ctxs:
        ms = [m for m in models if ctx <= m["model"]["context"]]
        base[ctx] = [run(m, ctx, *ref) for m in ms]
    for name, v in variants.items():
        line, far = f"{name:66s}", ""
        for ctx in ctxs:
            ms = [m for m in models if ctx <= m["model"]["context"]]
            new = [run(m, ctx, *v) for m in ms]
            q = [a["tok_s"] / b["tok_s"] for a, b in zip(new, base[ctx])]
            g = 100 * math.exp(sum(map(math.log, q)) / len(q)) - 100
            line += f" {g:+6.1f} ({sum(x['util'] >= .8995 for x in new):2d})"
            if ctx == 114400:
                e = sorted(zip(q, (m["file"] for m in ms), (b["util"] for b in base[ctx]), (x["util"] for x in new)))
                e = e[:show] if g <= 0 else e[:-show - 1:-1]
                far = ", ".join(f"{x[1]} {x[2]:.2f}->{x[3]:.2f}" for x in e if abs(x[0] - 1) > .003)
        print(line, "|", far)


idx = lambda a, b, **k: (lambda m: {**F, "scans": "index", "index": digits(m, a, b), "idx8": "digits", **k})
bst = lambda a, b, **k: (lambda m: {**F, "scans": "best", "index": digits(m, a, b), "idx8": "digits", **k})
if __name__ == "__main__":
    print("geometric mean of tokens/s against the first line, in brackets models with 0.9 or more of the flash; 8K, 32K, 114K, 294K tokens; then the models that change most at 114K")
    U = 8 / 9 * 64 * 8192 * 2 / 1e6                                     # FP4 expert tiles of 64 channels: 64 scores of 128 products per cycle and channel, 8 of 9 beats
    table({
        "study's proposal, mixing BF16": (STUDY,),
        "F: 88 tiles, 24 clusters, ring link 224, else as the study": (F,),
        "F, 92 tiles as 4 per half": ({**F, "f8": 2.5},),
        "F, ring link 1,536 bits (192)": ({**F, "tileb": 192e3},),
        "F, ring link 2,048 bits (256)": ({**F, "tileb": 256e3},),
        "F, slow corner 824 MHz: link of 1,792 bits 184": ({**F, "tileb": 184e3},),
        "F, HBM pieces of 512 bytes": ({**F, "grain": "pair"},),
        "F, HBM blocks of 4 KiB": ({**F, "grain": "block"},),
        "F, attention unit one score per cycle and 4 rows": ({**F, "exp_pipes": 1.0},),
        "F, two scores": ({**F, "exp_pipes": 2.0},),
        "F, one list of keys": ({**F, "streams": 1},),
        "F, two lists of keys": ({**F, "streams": 2},),
        "F, 32 clusters": ({**F, "lanes": 512},),
        "F, 16 clusters": ({**F, "lanes": 256},),
        f"F, index on FP4 tiles (FP4 {U:.2f}, FP8 {U / 2:.2f}) or FP8 tiles": (bst(U, U / 2),),
        "F, index only on FP4 tiles": (idx(U, U / 2),),
        "F, index only on FP4 tiles, FP8 keys and queries as FP4": (idx(U, U),),
        "F, not joined": ({**F, "joined": False},),
        "F, ring not first": ({**F, "rule": "half"},),
        "F, rows8 = 32": ({**F, "rows8": 32},),
    }, (F,))
