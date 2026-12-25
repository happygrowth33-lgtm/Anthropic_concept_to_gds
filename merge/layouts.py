#!/usr/bin/env python3
"""Which layouts are of the merged circuits: compares lay/runs/<run>/src with merge/repo.

  python3 layouts.py            one line per run (newest first per block) and one per circuit file -> results/layouts.md, results/layouts.json
A file counts as "same" if what the synthesis reads is the same; comments, white space and assertions do not count, they change no gate. If the text of a
file differs, the comparison goes on module by module, from the block of the run downwards: a file whose modules that the block uses are equal, and a
package of which the block uses no changed name, change no gate of this layout either ("used part the same")."""
import hashlib, json, re, time
from pathlib import Path
S = Path("$S"); HERE = S / "merge"; REPO, RUNS = HERE / "repo", S / "lay/runs"
md5 = lambda b: hashlib.md5(b).hexdigest()[:8]


def text(b):
    """What the synthesis reads: SYNTHESIS is set, no comments, white space as one blank."""
    stack = []; t = re.sub(rb'"(?:\\.|[^"\\])*"|/\*.*?\*/|//[^\n]*', lambda m: m[0] if m[0][:1] == b'"' else b" ", b, flags=re.S)
    out, on = [], [True]
    for l in t.split(b"\n"):
        w = l.split()
        if w[:1] in ([b"`ifdef"], [b"`ifndef"]): on.append(on[-1] and (w[1] != b"SYNTHESIS" or w[0] == b"`ifdef")); known = w[1] == b"SYNTHESIS"; stack.append(known); l = b"" if known else l
        elif w[:1] == [b"`else"]: known = stack[-1]; l = b"" if known else l; on[-1] = (on[-2] and not on[-1]) if known else on[-1]
        elif w[:1] == [b"`endif"]: known = stack.pop(); on.pop(); l = b"" if known else l
        if on[-1]: out.append(l)
    return b" ".join(b"\n".join(out).split())


code = lambda b: md5(text(b))
# other text, but shown to be the same logic at the size of the layout: {(module, md5 of the file in the run): who showed it, how}
PROVEN = {("hbf_blk_eng", "4558e6f8"): "hbf_blk_eng differs by one gate (ej_bad) that does not exist at full size: both versions read to the same 4,965 statements (blk 18:26, work_hbf_blk/same.py; repeated by integration 20:55)"}
WORD = re.compile(r"[A-Za-z_$][\w$]*")


def parts(files):
    """{module: (file, its text)}, {package: (file, {name: declaration})} of {file: bytes}"""
    mods, packs = {}, {}
    for f, b in files.items():
        t = text(b).decode(errors="replace")
        for m in re.finditer(r"\bmodule\s+(?:automatic\s+)?(\w+)\b.*?\bendmodule\b", t): mods[m[1]] = f, m[0]
        for m in re.finditer(r"\bpackage\s+(\w+)\s*;(.*?)\bendpackage\b", t):
            d = {}
            for s in re.findall(r"\bfunction\b.*?\bendfunction\b|(?:[^;{]|\{(?:[^{}]|\{[^{}]*\})*\})*;", m[2]):
                s = s.strip(); n = re.search(r"\bfunction\b[^(;]*?(\w+)\s*[(;]", s) or re.search(r"(\w+)\s*(?:\[[^\]]*\]\s*)*=", s) or re.search(r"(\w+)\s*;$", s)
                names = re.findall(r"\b(\w+)\s*(?:=[^,}]*)?(?=[,}])", s[s.index("{"):]) if s.startswith("typedef enum") and "{" in s else []
                last = re.search(r"(\w+)\s*;$", s)
                for x in {n[1] if n else s, *(names), *([last[1]] if last and s.startswith("typedef") else [])}: d[x] = s
            packs[m[1]] = f, d
    return mods, packs


def used(top, mods, packs):
    """Modules below `top`, and of every package the declarations that they need."""
    seen, todo = {}, [top]
    while todo:
        m = todo.pop()
        if m in seen or m not in mods: continue
        seen[m] = mods[m]; todo += [w for w in set(WORD.findall(mods[m][1])) if w in mods and w != m]
    words = set().union(*[set(WORD.findall(t)) for _, t in seen.values()]) if seen else set()
    need, more = {}, True
    while more:
        more = False
        for p, (f, d) in packs.items():
            for n, s in d.items():
                if n in words and (p, n) not in need: need[p, n] = s; words |= set(WORD.findall(s)); more = True
    return seen, need


if __name__ == "__main__":
    here = {str(p.relative_to(REPO)): p.read_bytes() for p in sorted((REPO / "rtl").rglob("*.sv"))}
    mine = {f: (md5(b), code(b)) for f, b in here.items()}; my_mods, my_packs = parts(here)
    runs, by = {}, {f: {} for f in mine}
    for r in sorted(RUNS.iterdir(), key=lambda p: -p.stat().st_mtime):
        src = r / "src/rtl"
        if not src.is_dir(): continue
        row = {"same": [], "comment": [], "used part the same": [], "other": [], "not in the set": []}; kind = {}; got = {}
        for p in sorted(src.rglob("*.sv")):
            f = str(p.relative_to(r / "src")); b = p.read_bytes(); got[f] = b
            kind[f] = "not in the set" if f not in mine else "same" if md5(b) == mine[f][0] else "comment" if code(b) == mine[f][1] else "other"
        block = r.name.split("_asap7")[0]; why = []; proof = []
        if any(k in ("other", "not in the set") for k in kind.values()):
            mods, packs = parts(got); top = block if block in mods else None
            if top:
                seen, need = used(top, mods, packs); boxes = {m for m, (f, t) in seen.items() if kind[f] == "not in the set" and len(re.findall(r"\b(?:always\w*|assign)\b", t)) == 0}
                diff = {m for m, (f, t) in seen.items() if m not in boxes and (m not in my_mods or my_mods[m][1] != t)}
                head = lambda t: {w for w in re.findall(r"(\w+)\s*(?=[,)])", t[:t.index(");") + 1])}                 # a box without contents: its ports must be those of the set
                diff |= {m for m in boxes if m not in my_mods or head(seen[m][1]) - set(WORD.findall(my_mods[m][1][:my_mods[m][1].index(");")]))}
                dpack = {(p, n) for (p, n), s in need.items() if p not in my_packs or my_packs[p][1].get(n) != s}
                shown = {m: PROVEN[m, md5(got[seen[m][0]])] for m in diff if m in seen and (m, md5(got[seen[m][0]])) in PROVEN}; diff -= set(shown); proof = list(shown.values())
                bad = {seen[m][0] for m in diff} | {packs[p][0] for p, _ in dpack}; why = sorted(diff) + sorted(f"{p}::{n}" for p, n in dpack)
                for f, k in kind.items():
                    if k in ("other", "not in the set") and f not in bad: kind[f] = "used part the same"
        for f, k in kind.items():
            row[k].append(f)
            if f in by: by[f].setdefault((k, md5(got[f])), []).append(r.name)
        state = (r / "state").read_text().strip() if (r / "state").exists() else "-"
        done = next((str(q.relative_to(r)) for q in r.glob("results/**/6_final.odb")), next((str(q.relative_to(r)) for q in r.glob("results/**/*.odb")), ""))
        runs[r.name] = {"block": block, "time": time.strftime("%d %H:%M", time.gmtime(r.stat().st_mtime)), "state": state, "layout": Path(done).name if done else "-", "why": why, "proof": proof, **row}
    old = lambda r: r["other"] or r["not in the set"]
    out = ["# Layouts against the merged circuits", "", f"merge/repo at {time.strftime('%d %b %H:%M', time.gmtime())} UTC. A file counts as the same if the synthesis reads the same: comments and assertions do not count, and of a file with several modules or a package only what the block uses.", "",
           "## Runs", "", "| block | run | last change | database | verdict | modules and names that differ | in these files |", "|---|---|---|---|---|---|---|"]
    for n, r in sorted(runs.items(), key=lambda x: (x[1]["block"], -(RUNS / x[0]).stat().st_mtime)):
        out.append(f"| {r['block']} | {n} | {r['time']} | {r['layout']} | {'OLDER circuit' if old(r) else 'of the merged circuit' + ('; ' + '; '.join(r['proof']) if r['proof'] else '')} | {' '.join(r['why'][:12]) + (' ...' if len(r['why']) > 12 else '') or '-'} | {' '.join(Path(f).name for f in r['other'] + r['not in the set']) or '-'} |")
    out += ["", "## Circuit files", "", "| file | md5 in the set | runs with the same code | runs with other code (md5) |", "|---|---|---|---|"]
    for f, v in by.items():
        good = [n for (k, _), ns in v.items() if k in ("same", "comment", "used part the same") for n in ns]; bad = [f"{n} ({h})" for (k, h), ns in v.items() if k == "other" for n in ns]
        out.append(f"| {f} | {mine[f][0]} | {len(good)}: {' '.join(good[:4]) or '-'}{' ...' if len(good) > 4 else ''} | {len(bad)}: {' '.join(bad[:4]) or '-'}{' ...' if len(bad) > 4 else ''} |")
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/layouts.md").write_text("\n".join(out) + "\n")
    (HERE / "results/layouts.json").write_text(json.dumps({"runs": runs, "files": {f: {"md5": mine[f][0], "runs": {f"{k.replace(' ', '_')} {h}": n for (k, h), n in v.items()}} for f, v in by.items()}}, indent=1) + "\n")
    new = {}
    for n, r in sorted(runs.items(), key=lambda x: -(RUNS / x[0]).stat().st_mtime): new.setdefault(r["block"], (n, r))
    print(f"{len(runs)} runs with a snapshot, {len(new)} blocks; newest run of each block:")
    for b, (n, r) in sorted(new.items()):
        print(f"  {'OLDER' if old(r) else 'ok   '} {n} ({r['time']}, {r['layout']})", *r["why"][:9], *([] if r["why"] else [Path(f).name for f in old(r)][:6]))
