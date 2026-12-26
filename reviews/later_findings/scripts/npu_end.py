"""Compute die's end of a flash channel (npu_flash_end): which registers that live on (rst_n) read, through gates, registers that a software reset of the
link (link_rst_n) or of the adapter (adp_rst_n) clears? A register without a reset belongs to the instance it stands in.

  python reviews/later_findings/scripts/npu_end.py [again]          needs yowasp-yosys; `again` translates the circuits anew"""
import json, os, re, subprocess, sys
from collections import defaultdict
from pathlib import Path
R = Path(__file__).resolve().parents[3]; W = Path(os.environ.get("BUILD_ROOT", R / "build")).resolve() / "later_findings/npu_end"; W.mkdir(parents=True, exist_ok=True); os.chdir(W)
AOU = R / "third_party/tt-oca-harness-aou/RTL"
files = [AOU / "packet_def_pkg.sv"] + sorted(p for p in AOU.rglob("*.*v") if p.stem in ("AOU_FDI_BRINGUP_CTRL", "AOU_TX_FDI_IF", "AOU_ACTIVATION_CTRL", "AOU_CORE_SFR", "AOU_SYNC_FIFO_NS1M"))
files += [R / f"rtl/hbf/hbf_{n}.sv" for n in ("pkg", "mgt_pkg", "csr_pkg", "sbreg_pkg", "sync", "sync_iso", "sync_req", "sync_bus", "sbreg_mux", "sbreg_host", "base_die_fdi")]
files += [p for p in sorted((R / "rtl/link").glob("hbf_*.sv")) if p.stem not in ("hbf_link_host", "hbf_link_core", "hbf_link_dev")] + sorted((R / "rtl/link").glob("npu_*.sv"))
files += [R / "rtl/ucie/ucie_adapter_pkg.sv", R / "rtl/ucie/ucie_adapter_wrap.sv", R / "rtl/ram_1r1w.sv", R / "rtl/engine/eng_fifo.sv", R / "rtl/hbf_rd_lane_ctl.sv", R / "rtl/hbf_rd_lane_dp.sv"]
files += [R / f"rtl/npu/{n}.sv" for n in ("npu_kit", "npu_link_tx", "npu_rd_lane", "npu_rd_core", "npu_flash_end")]
names = []
for f in files:
    t = f.read_text()
    if f.stem == "ucie_adapter_wrap":
        m = t.index("module ucie_adapter_wrap"); t = t[:t.index("\n);", m) + 3] + "\nendmodule\n"
    (W / f.name).write_text(t); names.append(f.name)
TOP = "npu_flash_end"
if not (W / "a.json").exists() or "again" in sys.argv:
    (W / "a.ys").write_text(f"read_slang --threads 1 --allow-use-before-declare --top {TOP} --blackboxed-module ucie_adapter_wrap --blackboxed-module ram_1r1w {' '.join(names)}\nproc\nflatten\nopt_clean\nwrite_json a.json\n")
    p = subprocess.run(["yowasp-yosys", "-q", "a.ys"], capture_output=True, text=True)
    if p.returncode: print(p.stdout[-1500:], p.stderr[-3000:]); sys.exit(1)
m = json.load(open("a.json"))["modules"][TOP]
name = {}
for n, w in m["netnames"].items():
    if not w.get("hide_name"):
        for i, b in enumerate(w["bits"]):
            if b not in name or len(n) < len(name[b][0]): name[b] = (n, i)
drv, flops, boxes = {}, {}, {}
for n, c in m["cells"].items():
    for p, d in c["port_directions"].items():
        if d == "output":
            for i, b in enumerate(c["connections"][p]): drv[b] = (n, p, i)
    if "dff" in c["type"] or "latch" in c["type"]: flops[n] = c
    elif not c["type"].startswith("$"): boxes[n] = c
    elif c["type"].startswith("$mem"): boxes[n] = c
kinds = defaultdict(int)
for c in m["cells"].values(): kinds[c["type"]] += 1
print(len(flops), "registers of", sum(len(c["connections"]["Q"]) for c in flops.values()), "bits; boxes", {c["type"] for c in boxes.values()})
def dom(n, c):
    pin = "ARST" if "ARST" in c["connections"] else "ALOAD" if "ALOAD" in c["connections"] else None
    if pin:
        r = name.get(c["connections"][pin][0], ("?", 0))[0]
        return "link" if r.endswith("link_rst_n") else "adp" if r.endswith("adp_rst_n") else "all" if r.endswith("rst_n") else f"? {r}"
    q = next((name[b][0] for b in c["connections"]["Q"] if b in name), n)
    return "link" if re.match(r"u_link\.(u_host|u_keep)\b", q) else "all"
D = {n: dom(n, c) for n, c in flops.items()}
print({d: sum(len(flops[n]["connections"]["Q"]) for n in flops if D[n] == d) for d in set(D.values())})
def bdom(n, c): return "adp" if c["type"].endswith("ucie_adapter_wrap") else "link" if re.match(r"(\$flatten\\)?\\?u_link\.\\?(u_host|u_keep)\b", n) else "all"
sys.setrecursionlimit(1000000)
memo = {}
def src(b):
    """registers and boxes behind a bit, through gates: (name, domain, was there an and with adp_on on the way)"""
    if b in memo: return memo[b]
    if isinstance(b, str) or b not in drv: memo[b] = frozenset(); return memo[b]
    n, p, i = drv[b]; c = m["cells"][n]; memo[b] = frozenset()
    if n in flops: out = frozenset({(name.get(b, (n, 0))[0], D[n])})
    elif n in boxes: out = frozenset({(f"{n}.{p}", bdom(n, c))})
    else:
        w = len(c["connections"]["Y"]); ins = [(q, x) for q, x in c["connections"].items() if c["port_directions"][q] == "input"]
        if c["type"] in ("$and", "$or", "$xor", "$xnor", "$not", "$mux", "$pos"): bits = [x[min(i, len(x) - 1)] for q, x in ins if q in "AB"] + (c["connections"]["S"] if c["type"] == "$mux" else [])
        elif c["type"] == "$pmux": bits = [c["connections"]["A"][i]] + c["connections"]["B"][i::w] + c["connections"]["S"]
        else: bits = [x for _, xx in ins for x in xx]
        out = frozenset().union(*(src(x) for x in bits)) if bits else frozenset()
    memo[b] = out
    return out
found = defaultdict(lambda: defaultdict(int))
def look(n, c, d, pins):
    for p in pins:
        for k, b in enumerate(c["connections"][p]):
            for s, sd in src(b):
                if (d == "all" and sd in ("link", "adp")) or (d == "link" and sd == "adp"):
                    to = next((name[q][0] for q in c["connections"].get("Q", []) if q in name), n) if n in flops else f"{n}.{p}"
                    found[(sd, d, re.sub(r"\[\d+\]", "[*]", s))][re.sub(r"\[\d+\]", "[*]", to)] += 1
for n, c in flops.items(): look(n, c, D[n], [p for p in c["connections"] if c["port_directions"][p] == "input" and p not in ("CLK", "ARST", "ALOAD")])
for n, c in boxes.items(): look(n, c, bdom(n, c), [p for p in c["connections"] if c["port_directions"][p] == "input" and p not in ("clk", "rst_n", "CLK")])
for (a, b, s), t in sorted(found.items()): print(f"{a} -> {b}: {s}  =>  {len(t)} registers or inputs, e.g. {sorted(t)[:4]}")
for q, v in m["ports"].items():
    if v["direction"] == "output":
        hit = {(s, d) for b in v["bits"] for s, d in src(b) if d != "all"}
        if hit: print("output", q, "comes from", sorted(hit)[:3], len(hit))
