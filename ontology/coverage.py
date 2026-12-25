"""Table of the HBF base die against the OCP specification: requirement, circuit, statements with their tests, state.

  python ontology/coverage.py            builds the ontology anew and writes docs/hbf_spec_coverage.md; python ontology/build.py does the same
  python ontology/coverage.py --check    prints the state only; exit code 1 if a link is broken or a test failed

The requirements stand in ontology/hbf_requirements.toml, their statements with tests and stored rows in rules/clauses.json, the states come from
ontology/chain.py: a statement counts as tested only if a test that would notice a breach has a stored result on the sources of today."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["tested", "older", "no result", "weak", "no test", "failed"]
MEANS = [("tested", "every statement has a test that would notice a breach, and its stored result is from today's sources"),
         ("older", "the same, but the circuit or the bench has changed since the run"),
         ("open", "a statement has no test, or a weak one that would not notice every breach, or a test without a stored result"),
         ("failed", "the newest stored result of a test is a failure"),
         ("part, left out", "decided, see the reason")]
NAMES = {"no test": "without a test", "no result": "without a stored result", "out": "left out"}
READING = {"reading": "our reading", "deviation": "different on purpose", "fault": "to be repaired", "gap": "known gap", "demand": "asked of others"}


def said(count):
    return ", ".join(f"{count[k]} {NAMES.get(k, k)}" for k in ORDER if count.get(k))


def parts(graph):
    of = lambda t: [o for o in graph["objects"] if o["type"] == t]                                     # noqa: E731
    built = {}
    for x in graph["links"]:
        if x["link"] == "built_in":
            built.setdefault(x["from"], []).append(x["to"].split("/")[-1])
    return of("need"), of("clause"), built, of("rule")


def write(graph, path=ROOT / "docs/hbf_spec_coverage.md"):
    needs, clauses, built, rules = parts(graph)
    name = {f"clause/{s}": n["name"] for n in needs for s in n["statements"]}
    all_needs, all_clauses = Counter(n["state"] for n in needs), Counter(c["state"] for c in clauses)
    order = ["tested", "older", "open", "failed", "part", "out"]
    cell = lambda text: str(text).replace("|", "\\|")                                                  # noqa: E731
    out = ["# HBF base die against the OCP HBF specification v0.7.0", "",
           "Made by `ontology/build.py` from `ontology/hbf_requirements.toml`, `rules/clauses.json` and the stored results. Every requirement is split into statements of the specification; "
           "a second reader has checked which test would notice if the circuit broke one. `python ontology/trace.py <line of the specification>` shows the tests and the stored rows behind it.", "",
           f"**{len(needs)} requirements**: " + ", ".join(f"{all_needs[k]} {NAMES.get(k, k)}" for k in order if all_needs[k]) + f". **{len(clauses)} statements**: {said(all_clauses)}.", ""]
    out += [f"- *{a}*: {b}." for a, b in MEANS]
    out += ["", "| Section | Requirement | Circuit | State | Statements | Reason |", "|---|---|---|---|---|---|"]
    out += [f"| {n['at']} | {cell(n['text'])} | {', '.join(f'`{m}`' for m in built.get(n['id'], []))} | {NAMES.get(n['state'], n['state'])} | {said(n.get('count', {}))} | {cell(n['why'])} |" for n in needs]
    out += ["", "## Statements without a full test", "", "| Line | Requirement | Statement | State | What would settle it |", "|---|---|---|---|---|"]
    out += [f"| {c['line']} | {name.get(c['id'], '')} | {cell(c['text'])} | {NAMES.get(c['state'], c['state'])} | {cell(c['missing_test'] or c['why'])} |" for c in clauses if c["state"] in ("no test", "weak", "failed")]
    out += ["", "## Our reading, and where we leave the specification", "", "| Line | Requirement | | |", "|---|---|---|---|"]
    out += [f"| {c['line']} | {name.get(c['id'], '')} | {READING[c['reading']['kind']]} | {cell(c['reading']['text'])}" + (f" Agreed change {c['reading']['later']} of `docs/design/round2.md`." if c["reading"].get("later") else "") + " |"
            for c in clauses if c.get("reading")]
    out += [f"| | {r['name']} | different on purpose | {cell(r['text'])} {cell(r['differs'][0].upper() + r['differs'][1:])}{'' if r['differs'].endswith('.') else '.'} |" for r in rules if r.get("differs")]
    path.write_text("\n".join(out) + "\n")


def main():
    sys.path.insert(0, str(ROOT / "ontology"))
    from trace import graph
    g = graph(False)
    needs, clauses, _, _ = parts(g)
    print(", ".join(f"{v} {NAMES.get(k, k)}" for k, v in Counter(n["state"] for n in needs).items()) + "; statements: " + said(Counter(c["state"] for c in clauses)))
    for c in clauses:
        if c["state"] == "failed":
            print(f"  failed: l. {c['line']} {c['text']}")
    for e in g.get("errors", []):
        print("  error:", e)
    if "--check" in sys.argv:
        sys.exit(bool(g.get("errors")) or any(c["state"] == "failed" for c in clauses))
    write(g)


if __name__ == "__main__":
    main()
