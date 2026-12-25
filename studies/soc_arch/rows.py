"""One row per model for the structured result, from fit.json, table3.json and the classes in models_md.py."""
import json
from models_md import cls
F = {m["model"]: m for m in json.load(open("$S/work_soc_models/fit.json"))["models"]}
T = json.load(open("table3.json"))
SHORT = {"attention: other key and value sizes than 256 and 192": lambda v: f"keys/values of {v} numbers", "attention: entries that are not blocks of 16 tokens": lambda v: {"all": "attention over all entries"}.get(v, f"entries: {v}"),
         "router: number of choices other than 4": lambda v: f"{v} choices", "router: other score than sigmoid + bias, normalised": lambda v: "router score " + v.split(",")[0].replace("sqrt_softplus", "sqrt softplus") + (" with a scale" if v.startswith("sigmoid") else ""),
         "engine: 8-bit activations": lambda v: "8-bit activations", "attention: several key/value heads": lambda v: f"{v} key/value heads", "index: other form than M4's": lambda v: "index " + v.split(",")[0] + "," + v.split(",")[1] + "," + v.split(",")[2],
         "engine: other function than SiLU x up": lambda v: {"silu, limit 10.0": "clamps at 10", "silu, limit 7.0": "clamps at 7 and a factor in the sigmoid", "relu2, limit -": "squared ReLU", "situ, limit -": "tanh-limited gate"}[v],
         "vector: residual streams, gates or blocks": lambda v: {"hyper": "several residual streams", "scaled": "scaled residuals", "blocks": "softmax over earlier blocks", "gated": "gated residuals"}[v], "vector: gates on the attention output": lambda v: "gate on the attention output",
         "memory: chosen pieces that are not whole 4 KiB blocks": lambda v: f"reads of {v} bytes", "attention: linear, a state per request": lambda v: {"delta": "linear attention with a state", "mamba2": "Mamba-2 states"}[v], "engine: more than 8 choices": lambda v: None,
         "attention: sink or bias in the softmax": lambda v: "sink or bias in the softmax", "table lookups in flash": lambda v: "tables in flash", "engine: experts without a gate": lambda v: "experts without gate", "engine: a norm of every expert's result": lambda v: "norm of every expert's result",
         "engine: experts of some layers in 8 bits": lambda v: "8-bit experts in some layers", "engine: more than 512 experts": lambda v: f"{v} experts per layer", "engine: choices without weights": lambda v: f"{v} choices without weights"}
FUT = {"Future A: many small latent experts": "2,048 experts per layer, 32 choices, latent attention, index 32 x 128", "Future B: 2-bit experts": "2-bit weights stay outside: it runs as a build with 4-bit weights; latent attention, index 32 x 128",
       "Future C: linear attention everywhere, looped layers": "768 experts, 12 choices, linear attention with a state in every layer (step 19)"}
rows = []
for r in T:
    m = r["model"]; ks = [c for c in ("8000", "114400", "294000") if c in r]
    name = {"8000": "8K", "114400": "114K", "294000": "294K"}
    if "use" in r[ks[0]]:
        after = "runs; flash busy " + ", ".join(f"{r[c]['use']:.2f}" for c in ks) + " at " + ", ".join(name[c] for c in ks) + "; " + ", ".join(f"{r[c]['tok_s']:,}" for c in ks) + " tokens/s"
    else:
        after = "runs (dense, no experts, flash unused); " + ", ".join(f"{r[c]['tok_s']:,}" for c in ks) + " tokens/s at " + ", ".join(name[c] for c in ks)
    if m.startswith("Future B"): after = "runs as a build with 4-bit weights; flash busy 0.99, 0.99, 1.00 at 8K, 114K, 294K; 2,264, 1,389, 538 tokens/s (fb.txt)"
    if m in F and F[m]["missing_today"]:
        miss = "; ".join(x for x in (SHORT[k](v) for k, v in F[m]["missing_today"].items()) if x)
    elif m in F:
        miss = "network, controller, unit for sums and sampling: all its circuits exist but are not joined"
    else:
        miss = next(v for k, v in FUT.items() if k[:8] == m[:8])
    rows.append(dict(model=m, today=cls.get(m, "expert path only"), after=after, what_is_missing=miss))
json.dump(rows, open("rows.json", "w"), indent=1)
import collections
print(collections.Counter(r["today"] for r in rows[:-3]), len(rows))
for r in rows: print(" | ".join(r.values()))
