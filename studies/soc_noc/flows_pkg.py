"""Prints what the package model says about traffic at the baseline (reads dev7/model, writes nothing there)."""
import sys, json
sys.path.insert(0, sys.argv[1] + "/dev7/model")
import package_model as pm
for m, ctx in (("m4", 294), ("v41f", 294)):
    M = pm.MODELS[m]
    r = pm.package(model=m, n=128, stacks=4, f8=2.5, hbm=19.2, ctx=ctx)
    print(m, json.dumps(r))
    # split
    n = 128
    rd = pm.HBM["read"] * 19.2e6
    step_us = r["step_ms"] * 1e3
    att = [n * 0 + M.att_w + n * M.att_req(i, ctx) for i in range(M.layers)]
    fixed = (M.att_w * M.layers + M.end_w) / 1e12
    kv = sum(n * M.att_req(i, ctx) for i in range(M.layers)) / 1e12
    print("  per step TB: fixed", fixed, "kv", kv, " mean TB/s fixed", fixed / (r["step_ms"] * 1e-3), "kv", kv / (r["step_ms"] * 1e-3))
    gaps = []
    f8 = 2.5
    for i in range(M.layers):
        read = M.att_w + n * M.att_req(i, ctx)
        t_mac = n * 2 * M.qtok * M.att_macs(i, ctx) / (f8 * 1e9)
        t_rd = read / (0.5 * rd)
        gaps.append((i, round(t_mac, 1), round(t_rd, 1), round(max(t_mac, t_rd) + 10, 1), round(read / 1e9, 3), round(read / 1e6 / (max(t_mac, t_rd) + 10), 2)))
    print("  layer, t_mac us, t_read us, gap us, GB read, TB/s while attention runs")
    for g in gaps[:12] + gaps[-4:]:
        print("   ", g)
    e_mac = n * 2 * M.end_macs / (f8 * 1e9); e_rd = M.end_w / (0.5 * rd)
    print("  end of step: t_mac", e_mac, "t_read", e_rd, "GB", M.end_w / 1e9, "TB/s", M.end_w / 1e6 / (max(e_mac, e_rd) + 10))
print("HBM read efficiency", pm.HBM)
