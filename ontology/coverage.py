"""Table of the HBF base die against the OCP specification: requirement, circuit, tests, state.

  python ontology/coverage.py            writes docs/hbf_spec_coverage.md
  python ontology/coverage.py --check    checks only; exit code 1 if a module or a test is missing or failed

A test is named "file.json#key" with file in results/; "a::b" is entry b of entry a. The entry counts as passed if it has `passed` > 0 and nothing
in `failed`, or `ok` = true. A requirement is "tested" when all of its tests passed, "built" when it has none yet, "being written" when one of its
modules stands in the list `unfinished`."""
import json, sys, tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
doc = tomllib.loads((ROOT / "ontology/hbf_requirements.toml").read_text())
needs, unfinished = doc["need"], set(doc.get("unfinished", []))
problems = []


def verdict(test):
    file, _, key = test.partition("#")
    path = ROOT / "results" / file
    if not path.exists(): return f"{file} is missing"
    entry = json.loads(path.read_text())
    for k in key.split("::") if key else []:
        entry = entry[int(k)] if isinstance(entry, list) else entry.get(k)
        if entry is None: return f"{test}: no such entry"
    good = entry is True or isinstance(entry, dict) and (entry.get("ok") is True or entry.get("passed", 0) and not entry.get("failed"))
    return "" if good else f"{test}: not passed"


rows, count = [], {}
for n in needs:
    gone = [m for m in n.get("rtl", []) if not (ROOT / "rtl" / (m if "/" in m else f"hbf/{m}")).with_suffix(".sv").exists()]
    bad = [v for v in map(verdict, n.get("tests", [])) if v]
    state = n.get("state") or ("tested" if n.get("tests") else "built")
    if state in ("built", "tested") and unfinished & set(n.get("rtl", [])): state = "being written"
    if gone or bad: state = "open"; problems += [f"{n['id']}: no module {m}" for m in gone] + [f"{n['id']}: {b}" for b in bad]
    if state in ("out", "part") and not n.get("why"): problems.append(f"{n['id']}: say why")
    count[state] = count.get(state, 0) + 1
    where = ", ".join(f"`{m.split('/')[-1]}`" for m in n.get("rtl", []))
    note = n.get("why", "") or ", ".join(sorted({t.split('#')[0] for t in n.get("tests", [])}))
    rows.append(f"| {n['at']} | {n['text']} | {where} | {dict(out='left out').get(state, state)} | {note} |")
print(", ".join(f"{v} {dict(out='left out').get(k, k)}" for k, v in count.items()))
for p in problems: print("  " + p)
if "--check" in sys.argv: sys.exit(bool(problems))
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs/hbf_spec_coverage.md").write_text(
    "# HBF base die against the OCP HBF specification v0.7.0\n\nMade by `ontology/coverage.py` from `ontology/hbf_requirements.toml` and the files in `results/`. *Built* means that the circuit is there; "
    "it does not mean that somebody has checked this requirement. Which tests exist: `REVIEW.md`, section 2.\n\n"
    + ", ".join(f"{v} {dict(out='left out').get(k, k)}" for k, v in count.items()) + ".\n\n| Section | Requirement | Circuit | State | Tests or reason |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
