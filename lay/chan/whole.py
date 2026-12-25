"""The clock of the complete channel: every block of the strip at three corners, the newest layout that has numbers, and which of them sets the clock.
A block counts with the ways between its own registers; its pins count in the line of the strip, where the real neighbours stand at both ends.
whole.py [file with the results of see/paths.sh for the strip, one line per corner: <TT|SS|FF> <worst set-up ps> <worst hold ps> <way>]"""
import re, sys
from pathlib import Path
L = Path("@ROOT@/lay"); C = ("TT", "SS", "FF"); rows = []
BLOCKS = "ucie_adapter_wrap hbf_link_dev hbf_route hbf_rd_core hbf_rd_dir hbf_rd_port hbf_ecc_dec hbf_wr_ctl hbf_wr_dir hbf_mgt hbf_blk hbf_boot hbf_dat".split()
for b in BLOCKS:
    best = None
    for r in sorted(L.glob(f"runs/{b}_asap7_*/signoff_TT.txt"), key=lambda p: p.stat().st_mtime):       # routed, wires extracted
        v = {c: dict(re.findall(r"SIGNOFF \S+ \S+ \S+ (\w+) (\S+)", (r.parent / f"signoff_{c}.txt").read_text())) if (r.parent / f"signoff_{c}.txt").exists() else {} for c in C}
        if all("fmax_mhz" in v[c] for c in C): best = (r.stat().st_mtime, r.parent.name, "routed", [float(v[c]["fmax_mhz"]) for c in C], [float(v[c].get("hold_reg_wns_ps", "nan")) for c in C])
    n = L / f"chan/early/{b}/numbers.txt"                                                               # placed, clock tree, wires estimated
    if n.exists() and (not best or n.stat().st_mtime > best[0]):
        t = n.read_text(); f, h = [], []
        for c in C:
            own = re.findall(rf"{c}: between its own registers \S+ ps, (\S+) MHz", t); s = re.findall(rf"{c}: clock tree .*? set-up (\S+), hold (\S+) ps", t)
            f.append(float(own[-1]) if own else 1e6 / (1000 - float(s[-1][0])) if s else float("nan")); h.append(float(s[-1][1]) if s else float("nan"))
        best = (n.stat().st_mtime, (L / f"chan/early/{b}/run").read_text().strip(), "placed", f, h)
    rows.append((b, *(best[1:] if best else ("-", "no clock tree yet", [float("nan")] * 3, [float("nan")] * 3))))
if len(sys.argv) > 1:
    w = {l.split()[0]: l.split(None, 3)[1:] for l in open(sys.argv[1]) if l[:2] in C}
    rows.append(("ways of the strip", "; ".join(f"{c}: {w[c][2].strip()}" for c in C if c in w), "placed", [1e6 / (1000 - float(w[c][0])) if c in w else float("nan") for c in C], [float(w[c][1]) if c in w else float("nan") for c in C]))
print(f"{'block':20s}{'state':20s}{'MHz TT':>8s}{'SS':>7s}{'FF':>7s}{'hold ps TT':>12s}{'SS':>7s}{'FF':>7s}  run")
for b, r, s, f, h in rows: print(f"{b:20s}{s:20s}{f[0]:8.0f}{f[1]:7.0f}{f[2]:7.0f}{h[0]:12.1f}{h[1]:7.1f}{h[2]:7.1f}  {r}")
for i, c in enumerate(C):
    m = min((x for x in rows if x[3][i] == x[3][i]), key=lambda x: x[3][i]); print(f"whole channel at {c}: {m[3][i]:.0f} MHz, set by {m[0]}" + (f" ({', '.join(x[0] for x in rows if x[3][i] != x[3][i])} not counted yet)" if any(x[3][i] != x[3][i] for x in rows) else ""))
