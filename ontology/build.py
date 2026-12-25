#!/usr/bin/env python3
"""Check the ontology and write graph.json with the values filled in from the result files.

  python ontology/build.py           writes graph.json and prints the state of every requirement
  python ontology/build.py --check   checks only, writes nothing. Exit code 1 if there is an error

Rules
  1. Every metric needs evidence. Measured and calculated values come from result files only.
  2. That result file must be listed in `files` of the verification object that is linked as evidence.
  3. Both ends of a link must have a type that schema.toml allows.
"""
import hashlib
import json
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HARD = {"rtl", "gate", "layout"}                 # values from actually running the design
TOL = 0.01                                       # within 1 % of the target counts as reached

schema = tomllib.loads((HERE / "schema.toml").read_text())
raw = tomllib.loads((HERE / "objects.toml").read_text())
errors, pending = [], []

objects = {}
for kind, rows in raw.items():
    if kind not in schema["types"]:
        errors.append(f"type not in the schema: {kind}")
        continue
    for o in rows:
        if o["id"] in objects:
            errors.append(f"id used twice: {o['id']}")
        objects[o["id"]] = o | {"type": kind}
        errors += [f"{o['id']}: {f} is missing" for f in schema["types"][kind]["need"] if f not in o]

links = []
for o in objects.values():
    for name, rule in schema["links"].items():
        for to in o.get(name, []):
            t = objects.get(to)
            if t is None:
                errors.append(f"{o['id']} -{name}-> {to}: no such object")
            elif o["type"] not in rule["from"] or t["type"] not in rule["to"]:
                errors.append(f"{o['id']} -{name}-> {to}: this link is not allowed from {o['type']} to {t['type']}")
            else:
                links.append({"from": o["id"], "to": to, "link": name})


def lookup(m):
    """Find the value of a metric in its result file. Exactly one row must match the conditions."""
    path = ROOT / m["file"]
    if not path.exists():
        return None
    rows = [r for r in json.loads(path.read_text()) if all(r.get(k) == v for k, v in m.get("where", {}).items())]
    if len(rows) > 1:
        errors.append(f"{m['id']}: {len(rows)} rows match the conditions")
    if not rows:
        return None
    v = rows[0].get(m["field"], m.get("default"))
    return None if v is None else round(v * m.get("scale", 1), 4)


for m in (o for o in objects.values() if o["type"] == "metric"):
    if not m.get("evidence"):
        errors.append(f"{m['id']}: metric without evidence")
    if m["basis"] == "paper":
        if any(objects[e]["type"] != "source" for e in m.get("evidence", []) if e in objects):
            errors.append(f"{m['id']}: the evidence of a value from the literature must be a source")
    else:
        if "value" in m:
            errors.append(f"{m['id']}: the value of a measured or calculated metric was written by hand")
        if not any(m.get("file") in objects[e].get("files", []) for e in m.get("evidence", []) if e in objects):
            errors.append(f"{m['id']}: {m.get('file')} is not in files of the linked verification")
        m["value"] = lookup(m)
    if m["value"] is None:
        pending.append(m["id"])
        m["ok"] = None
        continue
    req = objects[m["measures"][0]]
    goal = m.get("target", req["target"])
    m["target"] = goal
    m["ok"] = m["value"] <= goal if m.get("below") else m["value"] >= goal * (1 - TOL)

for r in (o for o in objects.values() if o["type"] == "requirement"):
    ms = [o for o in objects.values() if o["type"] == "metric" and r["id"] in o["measures"] and not o.get("reference") and o["ok"] is not None]
    good = [m for m in ms if m["ok"]]
    if not ms:
        r["status"] = "open"
    elif not good:
        r["status"] = "missed"
    elif len(good) < len(ms):
        r["status"] = "conditional"
    elif any(m["basis"] in HARD for m in good):
        r["status"] = "confirmed"
    else:
        r["status"] = "calculated"

for v in (o for o in objects.values() if o["type"] == "verification"):
    v["found"] = [{"file": f, "sha256": hashlib.sha256((ROOT / f).read_bytes()).hexdigest()[:12]} for f in v["files"] if (ROOT / f).exists()]
for g in (o for o in objects.values() if o["type"] == "layout"):
    if not (ROOT / g["file"]).exists():
        errors.append(f"{g['id']}: {g['file']} is missing")

if __name__ == "__main__":
    for r in (o for o in objects.values() if o["type"] == "requirement"):
        print(f"{r['status']:11s} {r['name']}")
        for m in objects.values():
            if m["type"] == "metric" and r["id"] in m["measures"]:
                cond = " / ".join(objects[s]["name"] for s in m.get("under", []))
                shown = "no value" if m["value"] is None else f"{m['value']:g} {m['unit']}"
                print(f"       {'reference' if m.get('reference') else 'reached' if m['ok'] else 'short' if m['ok'] is False else 'waiting':9s}  {shown:14s} {m['name']}" + (f" [{cond}]" if cond else ""))
    count = {}
    for o in objects.values():
        count[o["type"]] = count.get(o["type"], 0) + 1
    print("objects", count, "links", len(links))
    if pending:
        print("metrics waiting for a value:", ", ".join(pending))
    for e in errors:
        print("error:", e)
    if "--check" not in sys.argv and not errors:
        graph = {"objects": list(objects.values()), "links": links, "types": {k: v["name"] for k, v in schema["types"].items()},
                 "link_names": {k: v["name"] for k, v in schema["links"].items()}, "tolerance": TOL}
        (HERE / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1) + "\n")
    sys.exit(bool(errors))
