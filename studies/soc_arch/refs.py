"""Do all files and folders named in the brief exist?   python refs.py <brief>"""
import re, sys
from pathlib import Path
t = open(sys.argv[1]).read()
S = Path("$S"); V = {"$S": S, "$W": S / "work_soc_arch", "$E": S / "engine_repo/rtl", "$R": Path("rtl")}
places = [S / "work_soc_arch", S / "brief", S / "lay/plan", S / "work_soc_noc", S / "work_soc_models", S / "dev7/results", S / "work_engine", Path("this repository"), Path("results"), Path("tb/attn"), Path("tb")]
bad = 0
for q in sorted(set(re.findall(r"`([^`\n]+)`", t))):
    m = re.match(r"^(\$[SWER])/([\w./*{}-]+)", q)
    if m:
        p = V[m.group(1)]; pat = m.group(2).rstrip("/"); ok = any(p.glob(pat)) if "*" in pat else (p / pat).exists()
    elif re.match(r"^[\w/]+\.(py|json|md|txt|toml|sv|h)$", q): ok = any((p / q).exists() for p in places) or any(Path("this repository").rglob(Path(q).name))
    else: continue
    if not ok: bad += 1; print("not found:", q)
print("names not found:", bad)
