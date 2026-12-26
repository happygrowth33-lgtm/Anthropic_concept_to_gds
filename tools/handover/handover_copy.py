#!/usr/bin/env python3
"""python handover_copy.py <clone>: after snapshot2.py. Adds what a stranger needs to go on with the work: the engineers' hand-over notes with the files they name, the layout queue
(jobs, memories, state and reports of every run), the merge tools, the proofs, the answers to the outside review, the remaining working papers. Text is cleaned like in snapshot2.py;
prints every line that still holds something private and every file that was left out."""
import glob, json, os, re, shutil, sys, time
from pathlib import Path
S = Path("$S"); R = Path(sys.argv[1]); H = S / "handover"
src = (S / "dbg/snapshot2.py").read_text(); ns = {"re": re}; i = src.index("RULES = ["); exec(src[i:src.index("left = []")], ns)      # the same cleaning rules
RULES, BAD, HEAD = ns["RULES"], ns["BAD"], ns["HEAD"]
P = r"(?:$S|\$\{?S\}?)"
RULES = [(P + r"/lay/runs/", "lay/runs/"), (P + r"/lay/rtl_\w+/", ""), (P + r"/lay/", "lay/"), (P + r"/merge/repo/", ""), (P + r"/merge/", "merge/"), (P + r"/handover/notes/", "docs/handover/"),
         (P + r"/formal/", "formal/")] + RULES
TEXT = {".md", ".html", ".svg", ".pins", ".json", ".jsonl", ".toml", ".py", ".sv", ".v", ".svh", ".sh", ".txt", ".tcl", ".mk", ".sdc", ".js", ".c", ".h", ".hpp", ".f", ".cpp", ".lst", ".rpt", ".lef", ".lib", ".cfg",
        ".patch", ".diff", ".sby", ".ys", ".csv", ".log", ".md5", ".il", ".bi", ".sva", ".vh", ".ld", ".S", ".s", ".yml", ".yaml", ".css", ".inc", ".max", ".min", ".tsv", ".vlt", ".lyt", ".lyp", ""}
SKIP = re.compile(r"__pycache__|/sim_build/|/obj_dir/|/build/|\.pyc$|\.(odb|spef|def|o|a|so|fst|vcd|d|gch|npy|npz|bin|pdf|wdb|dat|gds)(\.gz)?$|/\.git/|\.ccache|libmdrc")
done, out = [], []; T0 = time.time()
def say(x): print(f"{time.time() - T0:6.0f} s {x}", flush=True)
def one(a, b, big=1_500_000):
    if re.fullmatch(r"results/[^/]+\.json|rules/answers|ontology/test_build\.py", str(b)): return      # test results come by the merge, not from the notes
    a, b = Path(a), R / b
    if SKIP.search(str(a)) or not a.is_file() or a.is_symlink(): out.append(f"{a}: kind"); return
    if a.name.endswith(".gds.gz"): big = 25_000_000
    if a.suffix == ".png": big = max(big, 4_000_000)
    if a.name.endswith((".json.gz", ".v.gz")): big = max(big, 8_000_000)
    if a.stat().st_size > big: out.append(f"{a}: {a.stat().st_size // 1024} KB"); return
    b.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(a, b); done.append(b)
    if a.stat().st_mode & 0o111: b.chmod(0o755)
def tree(a, b, big=400_000):
    for p in sorted(Path(a).rglob("*")):
        if p.is_file() and not p.is_symlink(): one(p, Path(b) / p.relative_to(a), big)
# lay/flow and lay/plan are links to flow/ and flow/plan (see the end), so that every command in the notes works as it is written
MAP = [(r"^work/lay/", "lay/"), (r"^(lay/|work/)?brief/notes_", "docs/notes/notes_"), (r"^(lay/|work/)?brief/", "docs/design/"), (r"^lay/notes/", "docs/notes/"), (r"^lay/write/NOTES.md", "docs/notes/notes_lay_write.md"),
       (r"^lay/flow/", "flow/"), (r"^lay/plan(/|$)", r"flow/plan\1"), (r"^plan/merge(/|$)", r"merge\1"), (r"^reviews/pr1/", "reviews/pull_request_1/"), (r"^docs/round2/", "work/round2/"), (r"^work/lay(/|$)", r"lay\1")]
def place(b):
    b = b.strip().strip("`").lstrip("/")
    for x, y in MAP: b = re.sub(x, y, b)
    return b
def braces(t):
    m = re.search(r"\{([^{}]*,[^{}]*)\}", t)
    return [t] if not m else [r for x in m[1].split(",") for r in braces(t[:m.start()] + x + t[m.end():])]
# ---- the notes and the files that they name
for f in sorted((H / "notes").glob("*.md")):
    t = f.read_text(); head, _, files = t.partition("## FILES"); (H / "clean").mkdir(exist_ok=True); g = H / "clean" / f.name
    fin = re.findall(r"^FINAL.*$", files, re.M); head = re.sub(r"\bbrief/notes_", "docs/notes/notes_", head); head = re.sub(r"(?<![\w/])brief/", "docs/design/", head)
    g.write_text(head.rstrip() + "\n" + "".join("\n" + x + "\n" for x in fin)); one(g, f"docs/handover/{f.name}")
    for l in files.splitlines():
        if "->" not in l or "<" in l.split("->")[0] or re.search(r"merge/repo/|merge/results/rows|/lay/runs/|rules/ready/", l.split("->")[0]): continue      # done elsewhere: circuits by snapshot2.py, layouts by gds_copy.py
        left, _, right = l.partition("->"); right = re.split(r"[\s`,;(]", right.strip().strip("`"))[0]
        if not right or not left.strip(" -*`").startswith("/"): continue
        names, folder, found = re.split(r"[,\s]+(?![^{}]*\})", left.strip(" -*`")), None, []
        for n in names:
            for x in braces(n):
                if not x or x == "and": continue
                if x.startswith("/"): folder = os.path.dirname(x)
                else: x = (folder + "/" + x) if not x.startswith(".") else found[-1][: found[-1].index(".")] + x if found else x
                hit = sorted(glob.glob(x)); found += hit
                if not hit: out.append(f"{f.name}: nothing at {x}")
        many = len(found) > 1 or right.endswith("/") or "*" in left; dst = place(right)
        for x in found:
            a = Path(x)
            if ".." in dst or str(a.resolve()).startswith("/r"): out.append(f"{f.name}: refused {a}"); continue
            if a.name in ("__pycache__", "runs", "work") and many: continue
            if f.name == "npu.md" and "/rtl/attn/" in x: dst = dst.replace("rtl/attn", "work/npu/attention_tile_new/rtl/attn", 1) if not dst.startswith("work/") else dst      # not in the common set yet
            if f.name in ("adapter.md", "link.md", "boot.md", "die.md") and dst.startswith(("tb/", "rtl/")): continue                                                                 # the common set is newer or the same
            b = Path(dst) / a.name if (many or (R / dst).is_dir()) and not a.is_dir() else Path(dst)
            if a.is_dir(): tree(a, Path(dst) / a.name if many and "*" in left else dst)
            else: one(a, b)
say("notes")
# ---- the layout queue: jobs, memories, state and reports of every run
L = S / "lay"; runs = []
for f in sorted((L / "jobs").glob("*.json")):
    j = json.loads(f.read_text()); run = j["run"]; w = L / "runs" / run; st = (w / "state").read_text().strip() if (w / "state").exists() else "queued"
    j["state"] = st; j["first_phase_done"] = (w / "quick.done").exists(); b = R / "lay/jobs" / f.name; b.parent.mkdir(parents=True, exist_ok=True); b.write_text(json.dumps(j, indent=1) + "\n"); done.append(b); runs.append(j)
    if not w.exists(): continue
    if run.endswith((".sim", ".read", ".check")):
        for p in [*w.glob("*.json"), *w.glob("steps")]: one(p, f"results/layout_runs/{run}/{p.name}", 250_000)
    else:
        for p in [*w.glob("signoff_*.txt"), *w.glob("*.json"), *w.glob("steps"), *w.glob("synth_sta.txt"), *w.glob("logs/asap7/*/base/*.json"), *w.glob("reports/asap7/*/base/*.rpt"), *w.glob("*.png")]:
            if "drc" in p.name and p.stat().st_size > 60_000: continue
            one(p, f"results/layout_runs/{run}/{p.name}", 250_000)
say("runs")
for d in ("rams", "write/rams", "host/rams_adapter", "read/rams", "npu_rams"):
    if (L / d).exists(): tree(L / d, f"lay/{d}", 3_000_000)
for f in ("judged.md", "ready.md", "synth_tests.json", "sims.json", "judged_notes.json", "ppa.md", "ppa.json", "quick.json"): (L / "plan" / f).exists() and one(L / "plan" / f, f"flow/plan/{f}")
for f in ("prio.py", "events.log"): one(L / f, f"lay/{f}")
say("memories")
# ---- the common set: tools, lists, rows
for p in sorted((S / "merge").iterdir()):
    if p.is_file() and p.suffix in (".py", ".toml", ".txt", ".md", ".sh"): one(p, f"merge/{p.name}")
for d in ("frozen", "hand", "round2", "results"):
    if (S / "merge" / d).exists(): tree(S / "merge" / d, f"merge/{d}")
say("merge")
# ---- working papers that snapshot2.py leaves out, answers to the outside review, checked requirements, review of the roofline
for f in ("layout_news", "planes", "merge", "step_model", "pr1", "handover", "wrapup"): one(S / f"brief/{f}.md", f"docs/design/{f}.md")
for f in ("decisions_new.toml", "lay_dec.js", "join_hbf_die.js", "test_hbf_die.js", "verify_blocks.js", "verify_hbf_die.js"): (S / "brief" / f).exists() and one(S / "brief" / f, f"docs/design/{f}")
for f in sorted((S / "pr1/answers").glob("*.json")): one(f, f"reviews/pull_request_1/answers/{f.name}")
one(S / "pr1/doc/draft.md", "reviews/2026-12-25_answers_to_pull_request_1.md")
for k in "ABC": (S / f"req/{k}_checked.json").exists() and one(S / f"req/{k}_checked.json", f"reviews/requirements/{k}_checked.json", 3_000_000)
for f in sorted((S / "roofreview").glob("*_checked.json")): one(f, f"reviews/roofline/{f.name}", 3_000_000)
for f in ("snapshot2.py", "handover_copy.py", "layrows.py", "links.py", "castidx.py", "edit_merged.py"): (S / "dbg" / f).exists() and one(S / "dbg" / f, f"tools/handover/{f}")
for f in ("blocks.py", "build.py", "stages.py", "raster.py"): (Path("@HOME@/block_status") / f).exists() and one(Path("@HOME@/block_status") / f, f"tools/block_status/{f}")
# ---- links, so that lay/flow/lay.py, lay/plan/... and lay/src work in a clone
for a, b in (("lay/flow", "../flow"), ("lay/plan", "../flow/plan"), ("lay/src", "..")):
    p = R / a; p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink(): p.unlink()
    elif p.exists(): shutil.copytree(p, R / os.path.normpath("lay/" + b), dirs_exist_ok=True) if a != "lay/src" else None; shutil.rmtree(p)
    p.symlink_to(b)
say("papers")
# ---- clean
left = []
for p in done:
    if not p.exists() or p.suffix not in TEXT: continue
    try: raw = p.read_text()
    except UnicodeDecodeError: out.append(f"{p.relative_to(R)}: no text, removed"); p.unlink(); continue
    t = raw
    for a, b in RULES: t = re.sub(a, b, t)
    rel = str(p.relative_to(R))
    if p.suffix == ".md":
        for d, h in HEAD.items():
            if rel.startswith(d) and not t.startswith("> **"): t = h + t
    if t != raw: p.write_text(t)
    for i, l in enumerate(t.splitlines(), 1):
        if BAD.search(l) and "anthropic_concept_to_gds" not in l.lower(): left.append(f"{rel}:{i}: {l.strip()[:170]}")
print(len(done), "files", sum(p.stat().st_size for p in done if p.exists()) // 1024, "KB"); (H / "left_out.txt").write_text("\n".join(out)); (H / "not_clean.txt").write_text("\n".join(left))
print(len(out), "left out (handover/left_out.txt)"); print(len(left), "lines not clean"); print("\n".join(left[:40]))
