#!/usr/bin/env python3
"""Follows the links of the ontology in both directions: where a thing comes from, and what shows that it holds.

  python ontology/trace.py channel_rate        a rule, or an object of objects.toml: requirement, metric, decision, source
  python ontology/trace.py hbf_therm           a module; also a test (file.py::name), a layout, a finding of the review (2.4)
  python ontology/trace.py 5.9.2.10            a section of the specification, l.2316 is a line of it
  python ontology/trace.py "192 GB/s"          everything else is looked for in names, values and texts
  python ontology/trace.py --holes             what has no test, no circuit, no layout, no value or a bad result

  -a        everything, not only the worst eight of a kind
  --stored  from the graph.json of the last build instead of the files of today

The chain is printed in one order, whatever one starts from: source, section and sentence of the specification, requirement, rule, module, test, layout,
metric, finding. From the start it goes up to the reasons and down to the evidence and never turns round, so that no neighbours come in.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Steps from an object of this type: a link, "<" in front if it is followed against its arrow, "." behind it if the way ends there
UP = {"run": ["<laid_out_as"], "test": ["<tested_by"], "verification": ["<evidence"], "layout": ["layout_of"], "metric": ["<shows_in", "measures", "compares"],
      "module": ["<governs", "<built_in", "part_of.", "<found_in."], "component": ["<satisfied_by"], "finding": ["breaks", "found_in."],
      "rule": ["states", "belongs_to", "serves"], "clause": ["belongs_to"], "requirement": ["derived_from", "changed_by", "waits_for"], "decision": [], "source": [], "need": []}
DOWN = {"source": ["<derived_from"], "decision": ["<changed_by", "<waits_for", "moved"], "need": ["<belongs_to", "built_in"], "clause": ["<states", "tested_by", "<breaks."],
        "requirement": ["<serves", "<measures", "<compares", "satisfied_by"], "component": ["<layout_of"], "rule": ["governs", "tested_by", "shows_in", "<breaks."],
        "module": ["laid_out_as"], "metric": ["evidence"], "finding": ["tested_by"], "scenario": [], "workload": []}
SHOWN = ["source", "decision", "need", "clause", "requirement", "rule", "component", "module", "test", "run", "layout", "metric", "verification", "finding"]
WORST = ["missing", "failed", "differs", "missed", "short", "open", "not answered", "none", "out", "no test", "part", "weak", "not run", "waiting", "not stated", "unknown", "older",
         "conditional", "calculated", "compared"]
MOST = 8


def rank(state):
    return next((i for i, w in enumerate(WORST) if state.startswith(w)), len(WORST))


class Trace:
    def __init__(self, graph):
        self.objects, self.names = {o["id"]: o for o in graph["objects"]}, graph["types"]
        self.steps = {}
        for x in graph["links"]:
            self.steps.setdefault((x["from"], x["link"]), []).append(x["to"])
            self.steps.setdefault((x["to"], "<" + x["link"]), []).append(x["from"])

    def go(self, i, link):
        return self.steps.get((i, link), [])

    def walk(self, starts, table):
        """Everything that one reaches in one direction."""
        seen, todo = dict.fromkeys(starts), list(starts)
        while todo:
            i = todo.pop(0)
            for link in table.get(self.objects[i]["type"], []):
                for n in self.go(i, link.rstrip(".")):
                    if n not in seen:
                        seen[n] = None
                        if link[-1] != ".":
                            todo.append(n)
        return seen

    # ------------------------------------------------------------------- what is meant
    def find(self, word):
        """Objects that a word on the command line means, and whether they are a sure hit."""
        o = self.objects
        if word in o:
            return [word], True
        if hits := [f"{t}/{word}" for t in self.names if f"{t}/{word}" in o]:
            return hits, True
        short = word.removeprefix("rtl/").removesuffix(".sv").rpartition("/")[2]
        if f"module/{short}" in o and re.fullmatch(r"[\w./-]+", word):
            return [f"module/{short}"], True
        if m := re.fullmatch(r"(?:l\.? ?)(\d+)", word):
            n = int(m[1])
            spans = {i: [(int(a), int(b or a)) for a, b in re.findall(r"\bl\. (\d+)(?:-(\d+))?", x["source"])] for i, x in o.items() if x["type"] == "rule"}
            return [i for i, x in o.items() if x["type"] == "clause" and x["line"] == n] + [i for i, s in spans.items() if any(a <= n <= b for a, b in s)], True
        if re.fullmatch(r"\d+(\.\d+)+", word):
            inside = lambda text: any(s == word or s.startswith(word + ".") for s in re.findall(r"\d+(?:\.\d+)+", text))       # noqa: E731
            return [i for i, x in o.items() if x["type"] == "need" and inside(x["at"]) or x["type"] == "clause" and inside(x["section"]) or x["type"] == "rule" and inside(x["source"].split(";")[0])], True
        look = word.lower()
        named = [i for i, x in o.items() if look in i.lower() or look in str(x["name"]).lower() or look == f"{x.get('value')} {x.get('unit') or ''}".strip().lower()]
        return named or [i for i, x in o.items() if look in json.dumps(x, ensure_ascii=False).lower()], False

    # ------------------------------------------------------------------- one line for one object
    def line(self, o):
        """(state, text)"""
        t, s = o["type"], o.get("state", "")
        if t == "rule":
            value = f" = {o['value']} {o.get('unit', '')}".rstrip() if "value" in o else ""
            return s, f"{o['name']}{value}: {o['text']} [{o['source']}]"
        if t == "need":
            return s, f"{o['name']}, {o['at']}: {o['text']}" + f" ({o['why']})" * bool(o["why"])
        if t == "clause":
            r = o.get("reading")
            more = [f"checked in {', '.join(o['checks'])}"] * bool(o["checks"]) + [f"missing: {o['missing_test']}"] * bool(o["missing_test"] and s in ("no test", "weak", "failed")) + \
                ([f"{r['kind']}: {r['text']}"] if r else [])
            return s, "\n".join([f"l. {o['line']} ({o['section']}): {o['text']}", *more])
        if t == "module":
            made = o["file"].startswith(("rtl/", "wip/")) and not o["file"].endswith("_pkg.sv")
            return "", o["file"] + "  (no layout)" * (made and not self.go(o["id"], "laid_out_as"))
        if t == "test":
            digest = f", sources {o['rows'][0]['digest']}" if o.get("rows") and o["rows"][0]["digest"] != "none" else ", nobody wrote down on which sources" if o.get("rows") else ""
            return s, o["name"] + f"  ({o['note']}{digest})" * bool(o["note"])
        if t == "run":
            v = [f"{o[k]:g} {u}" for k, u in (("fmax_mhz_TT", "MHz typical"), ("fmax_mhz_SS", "MHz slow"), ("route_drc", "routing violations")) if o.get(k) is not None]
            return s, f"{o['name']}: {', '.join(v)}" + f"  ({'; '.join(o['faults'])})" * bool(o["faults"])
        if t == "metric":
            shown = "no value" if o["value"] is None else f"{o['value']:g} {o['unit']}"
            goal = f", target {o['target']:g}" if o.get("target") is not None else ""
            under = " / ".join(self.objects[u]["name"] for u in o.get("under", []) if u in self.objects)
            why = "; ".join(x for x in (o.get("pending"), o.get("from"), o.get("compares") and o.get("why"), *o["against"], o.get("made") if o.get("age") in ("older", "unknown") else "") if x)
            to = ", ".join(f"{r} {self.objects[r]['status']}" for r in o.get("measures", []))
            return "compared" if o.get("compares") else s, f"{o['id']}: {shown}{goal}: {o['name']}" + f" [{under}]" * bool(under) + f"  ({why})" * bool(why) + f"  -> {to}" * bool(to)
        if t == "requirement":
            return o["status"], f"{o['id']}: {o['name']}" + f"  ({'; '.join(o['because'])})" * bool(o["because"])
        if t == "verification":
            return "failed" if o["failed"] else "", o["name"] + "".join(f"\n{'':18}$ {c}" for c in str(o.get("command") or "").splitlines() if c)
        if t == "finding":
            answer = "; ".join(o["why"] or o["where"][:3])
            return s, f"{o['name']} ({o['severity']}): {o['text']}" + f"  ({answer[:200]})" * bool(answer)
        if t == "decision":
            return "open" if o.get("open") else "", f"{o['id']}, {o['at']}: {o['name']}" + f"  ({o.get('open')})" * bool(o.get("open"))
        return s, f"{o['id']}: {o['name']}"

    def show(self, title, ids, most, start=()):
        rows = sorted(((*self.line(self.objects[i]), i in start) for i in ids), key=lambda x: (not x[2], rank(x[0])))
        if not rows:
            return
        count = Counter(s or "-" for s, *_ in rows)
        print(f"\n{title}" + (f"  {len(rows)}: " + ", ".join(f"{n} {s}" for s, n in sorted(count.items(), key=lambda x: rank(x[0]))) if len(rows) > 1 and set(count) != {"-"} else f"  {len(rows)}" * (len(rows) > 1)))
        for s, text, first in rows[:most]:
            print(f"{'>' if first else ' '} {s[:15]:15s} {text}")
        if len(rows) > most:
            print(f"  {'':15s} and {len(rows) - most} more, -a shows them")

    def places(self, o, most):
        """What repeats a rule, and in which state."""
        rows = sorted((f for f in o["places"] if f["column"] != "test result" or not f["place"].startswith("tb/")), key=lambda f: rank(f["state"]))
        if rows:
            print("\nplaces that repeat it  " + ", ".join(f"{c} {s}" for c, s in o["cells"].items() if s != "not stated"))
        for f in rows[:most]:
            print(f"  {f['state'][:15]:15s} {f['column']}: {f['place']}" + (f" = {f['value']}" if f["value"] != "" else "") + f"  ({f['note']})" * bool(f["note"]))
        if len(rows) > most:
            print(f"  {'':15s} and {len(rows) - most} more, -a shows them")

    def trace(self, starts, most):
        up, down = self.walk(starts, UP), self.walk(starts, DOWN)
        got = dict.fromkeys([*starts, *up, *down])
        far = {}                                        # a rule on a number has no module of its own: those of its section stand for it
        if not any(self.objects[i]["type"] == "module" for i in got) and all(self.objects[i]["type"] in ("rule", "clause", "metric") for i in starts):
            far = dict.fromkeys(m for i in got if self.objects[i]["type"] == "need" for m in self.go(i, "built_in"))
            far |= dict.fromkeys(r for m in list(far) for r in self.go(m, "laid_out_as"))
        for i in starts[:1]:
            if self.objects[i]["type"] == "rule" and len(starts) == 1:
                o = self.objects[i]
                print(f"rule {o['name']}: {o['text']}")
                if o.get("open"):
                    print(f"open question: {o['open']}")
                for h in o["holes"]:
                    print(f"hole: {h}")
        for t in SHOWN:
            self.show(self.names[t], [i for i in got if self.objects[i]["type"] == t], most, starts)
            if t == "rule":
                for i in starts if len(starts) == 1 and self.objects[starts[0]]["type"] == "rule" else ():
                    self.places(self.objects[i], most)
            if t in ("module", "run"):
                self.show(f"{self.names[t]}, by way of the section", [i for i in far if self.objects[i]["type"] == t], most)

    # ------------------------------------------------------------------- what is not there
    def holes(self, most):
        of = lambda t: [o for o in self.objects.values() if o["type"] == t]             # noqa: E731
        ids = lambda rows: [o["id"] for o in rows]                                      # noqa: E731
        used = {t for o in of("rule") for t in self.go(o["id"], "tested_by")}
        shown = lambda text, rows: self.show(text, ids(rows), most)                     # noqa: E731
        shown("requirements that are missed or have no value", [o for o in of("requirement") if o["status"] in ("missed", "open")])
        shown("rules that a place or a result contradicts", [o for o in of("rule") if o["state"] in ("differs", "missing")])
        shown("rules without any test", [o for o in of("rule") if not self.go(o["id"], "tested_by") and o["cells"]["test result"] == "not stated" and o["cells"]["layout"] == "not stated"])
        shown("rules that no circuit states", [o for o in of("rule") if o["cells"]["RTL"] == "not stated" and o["kind"] in ("code", "range", "invariant")])
        shown("rules with an open question", [o for o in of("rule") if o.get("open")])
        shown("statements of the specification without a full test", [o for o in of("clause") if o["state"] in ("no test", "weak", "failed")])
        shown("statements whose test has no stored result, or an older one", [o for o in of("clause") if o["state"] in ("no result", "older")])
        shown("sections of the specification that are not built or only in part", [o for o in of("need") if o["state"] in ("part", "out")])
        shown("sections of the specification that are open or failed", [o for o in of("need") if o["state"] in ("open", "failed")])
        shown("tests that failed", [o for o in of("test") if o["state"] == "failed"])
        shown("tests of a rule without a result on the sources of today", [o for o in of("test") if o["state"] in ("older", "not run") and o["id"] in used])
        shown("modules without a layout", [o for o in of("module") if o["file"].startswith("rtl/") and not o["file"].endswith("_pkg.sv") and not self.go(o["id"], "laid_out_as")])
        shown("layouts with a fault of their own", [o for o in of("run") if o["faults"]])
        shown("metrics without a value", [o for o in of("metric") if o["value"] is None])
        shown("findings that are open or not answered", [o for o in of("finding") if not o["state"].startswith(("repaired", "no fault"))])
        shown("findings without a rule that would have caught them", [o for o in of("finding") if not self.go(o["id"], "breaks")])


def graph(stored):
    """The graph of today, or that of the last build."""
    if stored:
        return json.loads((HERE / "graph.json").read_text())
    sys.path.insert(0, str(HERE))
    from build import Ontology
    from chain import Chain
    o = Ontology()
    Chain(o)
    o.texts()
    for e in o.errors:
        print("error:", e, file=sys.stderr)
    return json.loads(json.dumps(o.graph() | {"errors": o.errors}, ensure_ascii=False))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("words", nargs="*", metavar="id")
    a.add_argument("--holes", action="store_true")
    a.add_argument("--stored", action="store_true")
    a.add_argument("-a", "--all", action="store_true")
    o = a.parse_args()
    if not o.words and not o.holes:
        a.error("an id or --holes")
    t, most, lost = Trace(graph(o.stored)), 10 ** 6 if o.all else MOST, False
    for n, w in enumerate(o.words):
        print("\n" * bool(n) + "=" * 100 if len(o.words) > 1 else "", end="\n" if len(o.words) > 1 else "")
        hits, sure = t.find(w)
        if not hits:
            print(f"{w}: nothing has this id, name or text")
            lost = True
        elif sure or len(hits) == 1:
            t.trace(hits, most)
        else:
            print(f"{w}: {len(hits)} objects, trace one of them by its id")
            for i in hits[:most * 3]:
                print(f"  {i:28s} {t.objects[i]['type']:12s} {t.line(t.objects[i])[1].splitlines()[0][:150]}")
    if o.holes:
        t.holes(most)
    sys.exit(lost)


if __name__ == "__main__":
    main()
