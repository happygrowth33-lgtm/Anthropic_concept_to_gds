#!/usr/bin/env python3
"""old_rows.py: results/old_rows.txt (rules/rerun.py --list on the set, made by rows.py --old) as a table, one line per stored result file -> results/old_rows.md"""
import re
from pathlib import Path
H = Path(__file__).resolve().parent; L = (H / "results/old_rows.txt").read_text().splitlines(); rank = ""; units = []; end = []
for i, l in enumerate(L):
    if l.startswith("==="): rank = l[4:]
    elif m := re.match(r"(older|unknown|missing)\s+(\S+?)(#.*)?$", l): units.append(dict(rank=rank, state=m[1], file=m[2], time=L[i+1].strip().split(";")[0], why=L[i+1].strip().split("; ", 1)[-1], hangs=L[i+2].strip(), cmd=L[i+3].strip()))
    elif re.match(r"\d+ stored results|known times", l): end.append(l)
out = ["## Stored results whose circuits have changed", "", f"From `rules/rerun.py --list` on the set ({len(units)} rows of {len({u['file'] for u in units})} files). \"older\": the files behind the row have changed; \"unknown\": nobody wrote down on which files it ran. "
       "Every row can be repeated with `python rules/rerun.py --run <file name>`; the full list with the commands stands in `results/old_rows.txt`. " + " ".join(end) + ".", "", "| what hangs on it | file | rows | state | time on one core | values |", "|---|---|---|---|---|---|"]
seen = {}
for u in units: seen.setdefault((u["rank"], u["file"]), []).append(u)
for (r, f), us in seen.items():
    t = [u["time"] for u in us if u["time"] != "time unknown"]; h = list(dict.fromkeys(x for u in us for x in re.split(r", ", u["hangs"]) if x and x != "no value"))
    out.append(f"| {r} | {f} | {len(us)} | {', '.join(sorted({u['state'] for u in us}))} | {' + '.join(t[:3]) + (' + ...' if len(t) > 3 else '') or 'unknown'} | {', '.join(h[:5]) + (f' and {len(h) - 5} more' if len(h) > 5 else '') or '-'} |")
(H / "results/old_rows.md").write_text("\n".join(out) + "\n"); print("\n".join(out)[:3500]); print(len(units), "rows")
