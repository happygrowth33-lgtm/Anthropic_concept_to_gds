#!/usr/bin/env python3
"""Check the ontology and write graph.json with the values filled in from the result files.

  python ontology/build.py            writes graph.json and docs/hbf_spec_coverage.md, prints the state of every requirement
  python ontology/build.py --check    checks only, writes nothing. Exit code 1 if there is an error, or if a state is better than the one in graph.json
  python ontology/build.py --accept   writes graph.json although a state has become better: somebody has looked at it

Rules, sentences of the specification, modules, tests, layouts and findings are added by ontology/chain.py. python ontology/trace.py <id> follows the links.

Whatever is missing is an error: a file, a row, a key, a unit, a condition. Nothing counts as 0, and nothing passes because it is not there.
  1. The value of a metric comes from one row of a result file (`file`, `at`, `where`, `field`, `times`), or from the worst of several (`worst`), or it
     is calculated from published numbers (`published`). Its unit, the kind of evidence and its age follow from results/index.toml, see ontology/stored.py.
     In a formula stand names of the rule files (rules/*.toml) and numbers of the conditions, for example `planes`; the condition wins.
     `tell` names fields of the row that are shown beside the value.
  2. A metric `measures` a requirement. If it only `compares`, it is shown beside the requirement and says in `why` it does not count; that is not
     allowed for the only value of a case in the unit of the requirement. A metric without a value says in `pending` what it waits for.
  3. The target and its direction `aim` stand in the requirement. A metric can calculate its own target, but not type a number.
  4. What a row says against itself makes the metric miss: a failed verdict, wrong results, nothing compared, routing violations, negative hold time.
  5. Conditions: `under` names them, and a row that names a read time or a length of context must fit. If the requirement itself has `under`, only
     values under these conditions decide.

State of a requirement: the worst of its metrics, case by case. A case is a set of conditions that a metric names; a value counts in every case that
includes its own conditions. A metric with `part` is only a part of what is asked: it can spoil a case, but makes none.
  confirmed    measured on the circuit of today in every case, also under the cautious NAND condition
  older        the same, but the circuit or the bench has changed since the run
  calculated   reached in every case, but a value that it needs is only calculated or published
  conditional  reached in some cases; missed, or not measured, in others
  open         no case reached yet, a value is still missing
  missed       no case reaches the target
"""
import hashlib
import json
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "rules")]
from stored import Stored, Tree, Wrong, bad_tests, calc         # noqa: E402

HARD = {"rtl", "gate", "layout"}                 # values from actually running the design
TOL = 0.01                                       # within 1 % of the target counts as reached
STATES = ["missed", "open", "conditional", "calculated", "older", "confirmed"]
NEED = ["failed", "open", "older", "tested"]      # states of a section of the specification, see chain.py
RANK = ["short", "waiting", "calculated", "older", "reached"]                    # states of a metric, the worst first
AIMS = {"at least": lambda v, goal: v >= goal * (1 - TOL), "at most": lambda v, goal: v <= goal, "above": lambda v, goal: v > goal * (1 + TOL)}


def constants(root):
    """Numbers of the rule files with their units: {id: (value, unit)}."""
    out = {}
    for f in sorted((root / "rules").glob("*.toml")):
        d = tomllib.loads(f.read_text())
        out |= {r["id"]: (r["value"], r.get("unit") or "") for r in d.get("rule", []) if r["kind"] == "const"}
    return out


class Ontology:
    def __init__(self, root=HERE.parent, tree=None):
        self.root, self.errors, self.objects, self.links = root, [], {}, []
        self.schema = tomllib.loads((root / "ontology/schema.toml").read_text())
        self.stored = Stored(root, tree or Tree())
        self.names = constants(root)
        self.read(tomllib.loads((root / "ontology/objects.toml").read_text()))
        self.check_evidence()
        for m in self.all("metric"):
            self.metric(m)
        self.cautious = [s["id"] for s in self.all("scenario") if s.get("cautious")]
        if len(self.cautious) != 1:
            self.errors.append("exactly one scenario has to be the cautious one")
        for r in self.all("requirement"):
            self.requirement(r)
        self.commands()
        self.decisions()

    def all(self, kind):
        return [o for o in self.objects.values() if o["type"] == kind]

    # ------------------------------------------------------------------- frame
    def read(self, raw):
        for kind, rows in raw.items():
            rule = self.schema["types"].get(kind)
            if rule is None:
                self.errors.append(f"type not in the schema: {kind}")
                continue
            for o in rows:
                if o["id"] in self.objects:
                    self.errors.append(f"id used twice: {o['id']}")
                self.objects[o["id"]] = o | {"type": kind}
                self.errors += [f"{o['id']}: {f} is missing" for f in rule["need"] if o.get(f) in (None, "")]
                known = {"id", *rule["need"], *rule.get("may", []), *(n for n, x in self.schema["links"].items() if kind in x["from"])}
                self.errors += [f"{o['id']}: {f} has no meaning here" for f in o if f not in known]
        for o in self.objects.values():
            for name, rule in self.schema["links"].items():
                for to in o.get(name, []):
                    t = self.objects.get(to)
                    if t is None:
                        self.errors.append(f"{o['id']} -{name}-> {to}: no such object")
                    elif o["type"] not in rule["from"] or t["type"] not in rule["to"]:
                        self.errors.append(f"{o['id']} -{name}-> {to}: this link is not allowed from {o['type']} to {t['type']}")
                    else:
                        self.links.append({"from": o["id"], "to": to, "link": name})
        for r in self.all("requirement"):
            if r.get("aim") not in AIMS:
                self.errors.append(f"{r['id']}: aim has to be one of: {', '.join(AIMS)}")
        for g in self.all("layout"):
            if not (HERE.parent / g["file"]).exists():
                self.errors.append(f"{g['id']}: {g['file']} is missing")

    def check_evidence(self):
        """Files of every verification: there, listed, and which failed tests are among them."""
        for v in self.all("verification"):
            v["found"], v["failed"], v["command"] = [], [], []
            for f in v["files"]:
                path = self.root / f
                try:
                    self.stored.basis(f)
                    d = self.stored.load(f)
                except Wrong as e:
                    if not (v.get("pending") and not path.exists()):
                        self.errors.append(f"{v['id']}: {e}")
                    continue
                v["found"].append({"file": f, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:12]})
                v["failed"] += [f"{Path(f).name}: {t}" for t in bad_tests(d)]

    # ------------------------------------------------------------------- metrics
    def metric(self, m):
        """Fills in value, unit, basis, target, state."""
        m |= {"value": None, "target": None, "ok": None, "state": "waiting", "against": []}
        try:
            goals = m.get("measures", []) + m.get("compares", [])
            if not goals or m.get("measures") and m.get("compares"):
                raise Wrong("a metric measures a requirement or compares with one, not both and not none")
            if m.get("compares") and not m.get("why"):
                raise Wrong("say why it does not count")
            if not m.get("evidence"):
                raise Wrong("metric without evidence")
            kinds = {self.objects[e]["type"] for e in m["evidence"] if e in self.objects}
            if m.get("pending") and not m.get("file") and not m.get("published"):
                row, m["basis"] = None, "paper"         # nobody can measure it here: `pending` says who has to
            elif m.get("published"):
                if kinds != {"source"}:
                    raise Wrong("the evidence of a value from the literature has to be a source")
                row, m["basis"] = None, "paper" if re.fullmatch(r"\w+", m["published"]) else "model"
                m["value"] = round(calc(m["published"], self.numbers(m)), 4)
            else:
                if kinds != {"verification"} or not any(m.get("file") in self.objects[e]["files"] for e in m["evidence"]):
                    raise Wrong(f"{m.get('file')} is not in files of the linked verification")
                row = self.measured(m)
            m["state"] = "waiting" if m["value"] is None else "reached"
            if m["value"] is not None and m.get("measures"):
                self.judge(m, row)
        except Wrong as e:
            m["state"], m["ok"] = "waiting", None
            self.errors.append(f"{m['id']}: {e}")

    def numbers(self, m):
        """What a formula of this metric can name: numbers of the rules, and those of its conditions."""
        return {k: v for k, (v, _) in self.names.items()} | {k: v for u in m.get("under", []) for k, v in self.objects.get(u, {}).items() if isinstance(v, (int, float))}

    def measured(self, m):
        file, s = m["file"], self.stored
        m["basis"] = s.basis(file)
        try:
            rows = s.rows(file, m.get("where", {}), m.get("at", ())) if m.get("worst") else [s.row(file, m.get("where", {}), m.get("at", ()))]
            values = [s.value(file, r, m["field"], m["unit"], self.names, m.get("times", ())) for r in rows]
        except Wrong as e:
            if m.get("pending"):
                return None                     # it says why there is no value
            raise e
        aim = self.objects.get((m.get("measures") or m["compares"])[0], {}).get("aim")
        m["value"] = (max if aim == "at most" else min)(values)
        if m.get("pending"):
            raise Wrong(f"has a value now ({m['value']}), take `pending` away")
        row = rows[values.index(m["value"])]
        m["against"] = [f for r in rows for f in s.faults(file, r)] + [f"failed in the same bench: {t}" for e in m["evidence"] for t in self.objects[e]["failed"]]
        if m.get("worst"):
            m["from"] = " ".join(str(row[k]) for k in ("block", "variant") if row.get(k)) + f", the worst of {len(rows)}"
        if gone := [k for k in m.get("tell", []) if k not in row]:
            raise Wrong(f"`tell`: the row has no {', '.join(gone)}")
        if m.get("tell"):
            m["from"] = ", ".join(f"{k} {row[k]:,}" if isinstance(row[k], int) else f"{k} {row[k]}" for k in m["tell"])
            m["told"] = {k: row[k] for k in m["tell"]}
        m["age"], m["made"] = max((s.age(file, r) for r in rows), key=lambda x: ("today", "older", "unknown").index(x[0]))
        for v in (self.objects[e] for e in m["evidence"] if file in self.objects[e]["files"]):
            v["command"] += [c for c in [s.command(file, row)] if c not in v["command"]]
        self.conditions(m, row)
        return row

    def conditions(self, m, row):
        """The row must have been made under the conditions that the metric names. `under = []` says: the value does not depend on them."""
        under = [self.objects[u] for u in m.get("under", []) if u in self.objects]
        planes = row.get("planes", row.get("planes_per_channel", row.get("banks")))
        if "tr_us" in row and "tr_ns" not in row:
            row = row | {"tr_ns": round(row["tr_us"] * 1000)}
        for kind, there, fits in (("scenario", "tr_ns" in row or "nand" in row, lambda o: (row.get("tr_ns", o["tr_us"] * 1000) == round(o["tr_us"] * 1000)
                                   and planes in (None, o["planes"]) and row.get("nand", f"{o['tr_us']:g}us").startswith(f"{o['tr_us']:g}us"))),
                                  ("load", "ctx" in row, lambda o: row.get("ctx") == o.get("ctx", row.get("ctx"))),
                                  ("workload", False, lambda o: row.get("model", o["model"]) in (o["model"], *o.get("also", ())))):
            mine = [o for o in under if o["type"] == kind]
            if there and not mine and "under" not in m and (m.get("measures") or any(o["type"] == kind and fits(o) for o in self.objects.values())):
                raise Wrong(f"the row was made under a condition ({'read time ' + str(row.get('tr_ns', row.get('nand'))) if kind == 'scenario' else 'context ' + str(row['ctx'])}), `under` does not name it")
            for o in mine:
                if not fits(o):
                    raise Wrong(f"the row was not made under {o['id']}")

    def judge(self, m, row):
        req = self.objects[m["measures"][0]]
        goal, aim = m.pop("goal", None), req.get("aim")
        if m.get("unit") != req.get("unit") and not isinstance(goal, dict):
            raise Wrong(f"unit {m.get('unit') or 'none'}, its requirement has {req.get('unit') or 'none'}")
        if isinstance(goal, dict):              # from another row of the same file
            goal = self.stored.value(m["file"], self.stored.row(m["file"], m["where"] | goal.get("where", {})), goal["field"], m["unit"], self.names)
        elif goal is not None:
            if not isinstance(goal, str) or not any(c.isalpha() for c in goal):
                raise Wrong("a target is calculated, not typed")
            goal = calc(goal, self.numbers(m))
        m["target"] = req["target"] if goal is None else round(goal, 4)
        m["below"] = aim == "at most"
        reached = aim in AIMS and AIMS[aim](m["value"], m["target"])
        m["ok"] = reached and not m["against"]
        m["state"] = "short" if not m["ok"] else "calculated" if m["basis"] not in HARD else "reached" if m["age"] == "today" else "older"

    # ------------------------------------------------------------------- requirements
    def requirement(self, r):
        ms = [m for m in self.all("metric") if r["id"] in m.get("measures", [])]
        sets = dict.fromkeys(frozenset(m.get("under", [])) for m in ms if not m.get("part"))
        cases = {c: min((m["state"] for m in ms if set(m.get("under", [])) <= c), key=RANK.index) for c in sets}
        asked = set(r.get("under", []))         # conditions that the requirement itself names
        self.errors += [f"{m['id']}: {r['id']} is asked for under {' + '.join(sorted(asked))}, the metric is not" for m in ms if not asked <= set(m.get("under", []))]
        for m in (m for m in self.all("metric") if r["id"] in m.get("compares", []) and m.get("under") and m.get("unit") == r.get("unit") and asked <= set(m["under"])
                  and not any(set(m["under"]) == set(x.get("under", [])) for x in ms)):
            self.errors.append(f"{m['id']}: is the only value of {r['id']} under {' + '.join(m['under'])}, so it has to count")

        def name(c):
            if not c:                           # no condition: the metrics that hold it up
                return ", ".join(m["name"] for m in ms if not m.get("under") and m["state"] == cases[c]) if cases[c] in ("short", "waiting") else "in every case"
            return ", ".join(self.objects[u]["name"] for u in sorted(c, key=lambda u: (self.objects[u]["type"] != "scenario", u)) if u in self.objects)
        short, waiting = [c for c, s in cases.items() if s == "short"], [c for c, s in cases.items() if s == "waiting"]
        good = [c for c in cases if c not in short + waiting]
        nand = any(self.objects.get(u, {}).get("type") == "scenario" for c in cases for u in c)
        untried = nand and not any(u in self.cautious for c in cases for u in c)
        r["because"] = [f"missed: {name(c)}" for c in short] + [f"no value yet: {name(c)}" for c in waiting] + [f"not measured: {self.objects[u]['name']}" for u in self.cautious if untried]
        r["older"] = [m["id"] for m in ms if m.get("age") in ("older", "unknown")]
        r["cases"] = {name(c): s for c, s in cases.items()}
        r["status"] = ("missed" if short else "open") if not good else "conditional" if short or waiting or untried else \
            {"reached": "confirmed"}.get(worst := min((cases[c] for c in good), key=RANK.index), worst)

    def commands(self, most=3):
        """What to type for a verification: the lines that wrote the rows its metrics use."""
        for v in self.all("verification"):
            lines = v["command"] or [self.stored.files.get(Path(f).name, {}).get("command", "") for f in v["files"][:1]]
            v["command"] = "\n".join(lines[:most] + [f"# and {len(lines) - most} more, see results/index.toml"] * (len(lines) > most))

    def texts(self):
        """{{metric}} in a sentence is the value of that metric, {{metric.key}} another number of its row (named in `tell`), {{rule}} the number of a rule.
        {{16 * rule:.1f}} calculates and rounds. So a sentence says what the result files say today."""
        names = {k: v for k, (v, _) in self.names.items()} | {m["id"]: m["value"] for m in self.all("metric")}

        def number(m):
            of = {f"{o['id']}__{k}": v for o in self.all("metric") for k, v in o.get("told", {}).items()}
            v = calc(re.sub(r"\b([A-Za-z_]\w*)\.([A-Za-z_]\w*)", r"\1__\2", m[1]), names | of)
            return format(v, m[2]) if m[2] else f"{int(v):,}" if v == int(v) else f"{v:,g}"

        def said(o, where):
            for k, v in o.items():
                if isinstance(v, dict):
                    said(v, where)
                elif isinstance(v, str) and "{{" in v:
                    try:
                        o[k] = re.sub(r"\{\{([^{}:]+)(?::([^{}]*))?\}\}", number, v)
                    except (Wrong, ValueError) as e:
                        self.errors.append(f"{where}: {k}: {e}")
        for o in self.objects.values():
            said(o, o["id"])
        for m in self.all("metric"):
            m.pop("told", None)

    def decisions(self):
        """An open question is no decision: it has no choice in `after`, and nothing can have been changed by it."""
        for d in self.all("decision"):
            if d.get("open") and (d.get("after") or d.get("quote")):
                self.errors.append(f"{d['id']}: still open, but it says what was chosen")
        for x in self.links:
            if x["link"] == "changed_by" and self.objects[x["to"]].get("open"):
                self.errors.append(f"{x['from']}: changed by {x['to']}, which is still open")
            if x["link"] == "waits_for" and not self.objects[x["to"]].get("open"):
                self.errors.append(f"{x['from']}: waits for {x['to']}, which has been decided")

    # ------------------------------------------------------------------- output
    def graph(self):
        return {"objects": list(self.objects.values()), "links": self.links, "types": {k: v["name"] for k, v in self.schema["types"].items()},
                "link_names": {k: v["name"] for k, v in self.schema["links"].items()}, "tolerance": TOL}

    def risen(self, old):
        """Requirements, and sections of the specification, that stand better than in an earlier graph."""
        out = []
        for kind, key, order in (("requirement", "status", STATES), ("need", "state", NEED)):
            before = {o["id"]: o.get(key) for o in old["objects"] if o["type"] == kind}
            out += [f"{r['id']}: {before[r['id']]} -> {r[key]}" for r in self.all(kind) if before.get(r["id"]) in order and (r[key] not in order or order.index(r[key]) > order.index(before[r["id"]]))]
        return out


def show(o):
    for r in o.all("requirement"):
        print(f"{r['status']:11s} {r['name']}" + (f"  [{'; '.join(r['because'])}]" if r["because"] else "") + (f"  ({len(r['older'])} values older than the circuit)" if r["older"] else ""))
        for m in o.all("metric"):
            if r["id"] in m.get("measures", []) + m.get("compares", []):
                cond = " / ".join(o.objects[s]["name"] for s in m.get("under", []) if s in o.objects)
                shown = "no value" if m["value"] is None else f"{m['value']:g} {m['unit']}"
                why = "; ".join(x for x in (m.get("pending"), m.get("from"), *m["against"]) if x)
                print(f"       {'compared' if m.get('compares') else m['state']:10s} {shown:14s} {m['name']}" + f" [{cond}]" * bool(cond) + f"  ({why})" * bool(why))
    print("objects", dict(Counter(x["type"] for x in o.objects.values())), "links", len(o.links))
    print("states ", dict(Counter(r["status"] for r in o.all("requirement"))))


def main():
    import coverage
    from chain import Chain
    o = Ontology()
    Chain(o)
    o.texts()
    show(o)
    file = HERE / "graph.json"
    risen = o.risen(json.loads(file.read_text())) if file.exists() else []
    for e in o.errors:
        print("error:", e)
    for r in risen if "--accept" not in sys.argv else ():
        print("better than before, look at it and accept it with --accept:", r)
    bad = bool(o.errors or risen and "--accept" not in sys.argv)
    if "--check" not in sys.argv and not bad:
        file.write_text(json.dumps(o.graph(), ensure_ascii=False, indent=1) + "\n")
        coverage.write(o.graph())
    sys.exit(bad)


if __name__ == "__main__":
    main()
