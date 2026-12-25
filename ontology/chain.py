"""Adds to the ontology what nobody has to type: rules, clauses of the specification, modules, tests, layouts and findings, with the links between them.

  rules/*.toml                      rules, compared with everything that repeats them by rules/check.py
  rules/clauses.json                statements of the specification and the tests that check them, made by ontology/take.py from lists that a second reader has checked
  rules/findings.toml, answers.json faults that a review found and what became of them
  ontology/hbf_requirements.toml    needs: groups of statements with the modules that serve them
  results/layout.json, index.toml   layouts of modules
What the repository itself does not show, proves nothing: a test counts with its stored result, on the sources of today.
  state of a statement   failed | no test | weak (the test would not see every breach) | no result (nothing is stored) | older (than the circuit) | tested
  state of a need        out, part (a decision, see `why`), otherwise from the worst of its statements: failed | open (no test, weak or no result) | older | tested
A link that breaks is an error: a statement that is in one list only, a test that no bench has, a stored row that is gone.
An id is the name with its type in front: rule/page_bytes, module/hbf_therm, finding/2.4, need/5_9_2_10, test/tb/hbf_wr/test_hbf_wr.py::late.
"""
import json
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

from coverage import READING
from stored import ROOT, Wrong

sys.path.insert(0, str(ROOT / "rules"))
import check                                        # noqa: E402
from evidence import Evidence, stored               # noqa: E402

DONE = ("repaired", "no fault")
BAD = ("differs", "missing", "failed")
PART_OF = [("rtl/hbf_rd_lane.sv", "lane"), ("rtl/weight_stage.sv", "stage"), ("rtl/pe_row_fp4.sv", "tile4"), ("rtl/pe_group_fp4.sv", "tile4"), ("rtl/mac_tile_fp4.sv", "tile4"), ("rtl/hbf/", "hbf_die"), ("rtl/hbf_ecc/", "hbf_die"),
           ("rtl/link/", "link"), ("rtl/ucie/", "link"), ("rtl/hbm/", "hbm"), ("rtl/attn/", "attn")]


def lists():
    """The requirements of the specification, and their statements."""
    return tomllib.loads((ROOT / "ontology/hbf_requirements.toml").read_text()), json.loads((ROOT / "rules/clauses.json").read_text())


def about(answer, finding):
    """An answer 5.1.2 belongs to finding 5.1, an answer 4.5 to the findings 4.5a and 4.5b."""
    return answer == finding or answer.startswith(finding + ".") or re.fullmatch(re.escape(answer) + "[a-z]", finding)


class Chain:
    def __init__(self, onto):
        self.o, self.ev = onto, Evidence()
        self.o.errors += [f"stored tests: {x}" for x in self.ev.trouble]
        self.rules = check.Rules()
        check.bound_results()
        check.run(self.rules, self.ev)
        self.doc, self.list = lists()
        self.needs()
        self.add_rules()
        self.clauses()
        self.findings()
        self.layouts()

    # ------------------------------------------------------------------- one object, one link
    def put(self, typ, name, **fields):
        key = f"{typ}/{name}"
        if key not in self.o.objects:
            self.o.objects[key] = {"id": key, "type": typ, "name": name} | fields
        return key

    def link(self, a, name, b):
        """Both ends have to be there."""
        if b not in self.o.objects:
            self.o.errors.append(f"{a} -{name}-> {b}: no such object")
        elif (x := {"from": a, "to": b, "link": name}) not in self.o.links[self.start:]:
            self.o.links.append(x)

    start = 0

    def module(self, file):
        """A source file as an object; the part of the design it belongs to."""
        path = ROOT / file
        if not path.exists():
            self.o.errors.append(f"{file}: no such file")
            return None
        key = self.put("module", path.stem if file.endswith(".sv") else file, file=file)
        part = next((c for start, c in PART_OF if file.startswith(start)), None)
        if part:
            self.link(key, "part_of", part)
        return key

    def test(self, name):
        state, why = self.ev.of(name)
        return self.put("test", name, state=state, note=why, rows=self.ev.rows(name)[:4])

    # ------------------------------------------------------------------- the kinds of objects
    def needs(self):
        for n in self.doc["need"]:
            if n.get("state") and (n["state"] not in ("part", "out") or not n.get("why")):
                self.o.errors.append(f"need {n['id']}: the only states somebody can type are part and out, with a reason")
            key = self.put("need", n["id"], text=n["text"], at=n["at"], state=n.get("state", "built"), why=n.get("why", ""), statements=n.get("statements", []))
            for m in n.get("rtl", []):
                f = f"rtl/{m if '/' in m else 'hbf/' + m}".removesuffix(".sv") + ".sv"
                if k := self.module(f):
                    self.link(key, "built_in", k)

    def add_rules(self):
        self.start = len(self.o.links)
        for r in self.rules:
            cells = {c: check.cell(r, c) for c in check.COLUMNS}
            worst = max(cells.values(), key=check.ORDER.index)
            key = self.put("rule", r["id"], text=r["text"], kind=r["kind"], source=r["source"], state=worst, cells=cells, holes=r["gaps"], places=[f for f in r["found"]],
                           **{k: r[k] for k in ("value", "unit", "open", "differs") if k in r})
            for n in r.get("need", []):
                self.link(key, "belongs_to", f"need/{n}")
            files = {f["place"].split(":")[0].split("#")[0].split("~")[0] for f in r["found"] if f["column"] == "RTL"}
            for f in sorted(x for x in files if x.startswith("rtl/") and x.endswith(".sv") and (ROOT / x).exists()):
                if k := self.module(f):
                    self.link(key, "governs", k)
            for t in r.get("test", []):
                self.link(key, "tested_by", self.test(t))
            for g in r.get("goal", []):
                self.link(key, "serves", g)
            for m in r.get("metric", []):
                self.link(key, "shows_in", m)

    def clauses(self):
        spans = {}
        for r in self.rules:
            for a, b in re.findall(r"\bl\. (\d+)(?:-(\d+))?", r["source"]):
                spans.setdefault(f"rule/{r['id']}", []).append((int(a), int(b or a)))
            for x in (x["at"] for x in r.get("fields", []) if x.get("at")):
                spans.setdefault(f"rule/{r['id']}", []).append((x, x))
        listed = {s: n["name"] for n in self.o.objects.values() if n["type"] == "need" for s in n["statements"]}
        added = {x["statement"]: x for x in self.doc.get("added", [])}
        hurt = {s: x for x in check.known_faults(self.ev) for s in x.get("statements", [])}
        for c in self.list:
            if f"clause/{c['id']}" in self.o.objects:
                self.o.errors.append(f"rules/clauses.json: {c['id']} stands there twice")
            if listed.pop(c["id"], None) != c["need"]:
                self.o.errors.append(f"ontology/hbf_requirements.toml: {c['need']} does not list the statement {c['id']}")
            if c["verdict"] not in ("tested", "weak", "none") or c["verdict"] != "none" and not (c["tests"] or c["rows"] or c["checks"] or c["absent"]):
                self.o.errors.append(f"rules/clauses.json: {c['id']} is called {c['verdict']}, but names no test")
            new = added.pop(c["id"], {"test": []})["test"]              # written after the statement was checked: they alone decide, and only when the bench has them
            if away := [x for x in new if self.ev.of(x)[0] == "missing"]:
                c, new = c | {"missing_test": f"written, but not in these files yet: {', '.join(away)}"}, []
            elif new:
                c = c | {"verdict": "tested", "tests": c["tests"] + [x for x in new if x not in c["tests"]], "missing_test": ""}
            fault = hurt.pop(c["id"], None)
            if fault:
                c = c | {"missing_test": f"Known fault {fault['id']}: {fault['text']}"}
            states = [self.ev.of(x)[0] for x in new or c["tests"]] + ([] if new else [self.row(c["id"], x) for x in c["rows"]])
            self.o.errors += [f"statement {c['id']}: no bench has the test {x}" for x, s in zip(new or c["tests"], states) if s == "missing"]
            state = {"none": "no test", "weak": "weak"}.get(c["verdict"]) or next((name for s, name in (("failed", "failed"), ("ok", "tested"), ("older", "older")) if s in states), "no result")
            key = self.put("clause", c["id"], text=c["text"], line=c["line"], section=c["section"], state="failed" if fault or "failed" in states else state, verdict=c["verdict"], missing_test=c["missing_test"],
                           why=c["why"], checks=c["checks"], rows=c["rows"], absent=c["absent"])
            self.link(key, "belongs_to", f"need/{c['need']}")
            for x in c["tests"]:
                self.link(key, "tested_by", self.test(x))
            for rule, lines in spans.items():
                if any(a <= c["line"] <= b for a, b in lines):
                    self.link(rule, "states", key)
        self.o.errors += [f"rules/clauses.json: the statement {s} of {n} is gone" for s, n in listed.items()]
        self.o.errors += [f"ontology/hbf_requirements.toml: a test was added for {s}, which is no statement" for s in added]
        self.o.errors += [f"rules/findings.toml: {x['id']} breaks {s}, which is no statement" for s, x in hurt.items()]
        later = set(re.findall(r"(?m)^\| (\d+) \|", (ROOT / "docs/design/round2.md").read_text()))
        for x in self.doc.get("reading", []):
            if x["kind"] not in READING or not x.get("text") or "later" in x and str(x["later"]) not in later:
                self.o.errors.append(f"ontology/hbf_requirements.toml: our reading of {x['statement']} has no kind, no text, or a number that docs/design/round2.md does not have")
            if (key := f"clause/{x['statement']}") not in self.o.objects:
                self.o.errors.append(f"ontology/hbf_requirements.toml: there is no statement {x['statement']} to read")
            else:
                self.o.objects[key]["reading"] = {k: x[k] for k in ("kind", "text", "later") if k in x}
        for n in (n for n in self.o.objects.values() if n["type"] == "need"):
            count = Counter(self.o.objects[f"clause/{s}"]["state"] for s in n["statements"] if f"clause/{s}" in self.o.objects)
            n["count"] = dict(count)
            if n["state"] == "built" and count:
                n["state"] = "failed" if count["failed"] else "open" if any(count[s] for s in ("no test", "weak", "no result")) else "older" if count["older"] else "tested"

    def row(self, statement, name):
        """State of a stored row that a statement names, in the words of rules/evidence.py."""
        file, _, key = name.partition("#")
        row = stored(file, key)
        if file in self.ev.files:       # the verdicts of a bench are looked up test by test, a newer run may have replaced this row
            return ""
        if row is None:
            self.o.errors.append(f"statement {statement}: results/{file} has no row {key}")
            return ""
        try:
            if isinstance(row, dict) and self.o.stored.faults(file, row):
                return "failed"
            return {"today": "ok"}.get(self.o.stored.age(f"results/{file}", row if isinstance(row, dict) else None)[0], "older")
        except Wrong:                                   # not in results/index.toml: nobody knows on which sources
            return "older"

    def findings(self):
        answers = json.loads(f.read_text()) if (f := ROOT / "rules/answers.json").exists() else {}
        listed = tomllib.loads((ROOT / "rules/findings.toml").read_text())["finding"]
        ids, known = [x["id"] for x in listed], [x["id"] for x in check.known_faults(self.ev)]
        for x in listed:
            mine = [a for k, v in answers.items() for a in v if about(k, x["id"]) and (k == x["id"] or k not in ids)]
            states = [a["state"] for a in mine]
            state = "not answered" if not mine else next((s for s in states if not s.startswith(DONE)), next((s for s in states if s.startswith("repaired")), states[0]))
            if "until" in x:                                # found by ourselves: the tests decide, nobody types it
                state = "open" if x["id"] in known else "repaired now"
            key = self.put("finding", x["id"], text=x["text"], severity=x["severity"], state=state, where=list(dict.fromkeys(w for a in mine for w in a["where"])), said=[a["test"] for a in mine if a["test"]],
                           why=[a["why"] for a in mine if a["state"] == "no fault"])
            for f in x["at"]:
                if not (ROOT / f).exists():
                    self.o.errors.append(f"finding {x['id']}: {f} is not there")
                elif f.endswith((".sv", ".py")) and (k := self.module(f)):
                    self.link(key, "found_in", k)
            for r in [f"rule/{r}" for r in x["rule"]] + [f"clause/{s}" for s in x.get("statements", [])]:
                self.link(key, "breaks", r)
            for t in (t for a in mine for t in a["tests"]):
                self.link(key, "tested_by", self.test(t))
        for k in answers:
            if not any(about(k, i) for i in ids):
                self.o.errors.append(f"rules/answers.json: there is no finding {k}")

    def layouts(self):
        """Every row of results/layout.json at the module it was made from."""
        for r in self.o.stored.load("results/layout.json"):
            try:
                age, why = self.o.stored.age("results/layout.json", r)
            except Wrong as e:
                age, why = "unknown", str(e)
            start = next((x["start"] for x in self.o.stored.entry("layout.json")["row"] if all(r.get(k) == v for k, v in x["where"].items())), [])
            name = " ".join(str(r[k]) for k in ("block", "node", "clock_ps", "variant") if r.get(k))
            faults = self.o.stored.faults("layout.json", r)
            key = self.put("run", name, state=age, note=why, faults=faults, **{k: r.get(k) for k in ("fmax_mhz_TT", "fmax_mhz_SS", "route_drc", "die_um2")})
            for f in start:
                if k := self.module(f):
                    self.link(k, "laid_out_as", key)
