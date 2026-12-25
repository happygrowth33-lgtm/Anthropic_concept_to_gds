from copies import *
for f in ("kimi-k3.1-pro", "mistral-large-4", "glm-5.4", "deepseek-v3.2", "qwen3.8-2.4t"):
    m = next(x for x in models if x["file"] == f)
    c = min(114400, m["model"]["context"])
    for name, cost, hw in (("one", passing(0, 0, 0, 0), D), ("two, weights read twice", passing(0, 0, 0, 0), {**D, "copies": 2}), ("+ (same)", two(0, 0, 0, 0), {**D, "copies": 2}),
                           ("+ fill of a die", two(0, 0, 0, 0), {**D, "copies": 2, "fill": own(cut)}), ("+ operand load of a die", two(0, 0, 0, 0), D2)):
        mf.cost = cost
        r = run(m, c, hw)
        print(f"{f:18s} {name:26s} requests {r['requests']:4d} (room {r['max_requests']}) use {r['util']:.2f} gap {r['att_share']} tokens/s {r['tok_s']} HBM {r['hbm_gb']} GB, per request {r['kv_gb']} GB")
