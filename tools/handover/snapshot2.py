#!/usr/bin/env python3
"""Collect everything that belongs to the design into a clone of the repository: snapshot.py <clone>.

Can be run again at every milestone. Text is cleaned of the paths of this machine; the run stops if a word that must not
be published is left over.
"""
import json
import re
import shutil
import sys
from pathlib import Path

S = Path("$S")
M = Path("this repository")
R = Path(sys.argv[1])
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "sim_build", "obj_dir", "*.fst", "*.vcd", "*.log", "*.o", "*.d", ".pytest_cache", "build")
done = []                                       # every file written by this run


def tree(src, dst):
    src, dst = Path(src), R / dst
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=SKIP)
    done.extend(p for p in dst.rglob("*") if p.is_file())


def one(src, dst):
    src, dst = Path(src), R / dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    if src.stat().st_mode & 0o111:
        dst.chmod(0o755)
    done.append(dst)


# ------------------------------------------------------------ circuits and benches: the merged set, one version of every file
G = S / "merge/repo"
for d in ("rtl", "tb"):
    tree(G / d, d)
tree(G / "third_party", "third_party")
if (R / "wip").exists(): shutil.rmtree(R / "wip")                       # expert engine and FP4 tile are part of the set now
# results: the rows of the owners; where the merged set has run the same file later, its rows
PRE = ("attn_", "ecc_", "engine_", "hbf_", "hbm_", "vec_", "link_", "ucie_")
best = {}
for src in (S / "engine_repo/results", S / "work_hbm/results", S / "work_link/results", S / "ucie_repo/results", M / "results"):
    for f in src.glob("*.json"):
        if f.name.startswith(PRE) and not (f.name == "hbf_top_tests.json" and "WR=easy" in f.read_text()): best[f.name] = f
for f in best.values(): one(f, f"results/{f.name}")
for f in ("link_slice.json", "link_stack.json", "hbm_efficiency.json"):
    one(S / "dev7/results" / f, f"results/{f}")
for f in ("merge/report.md",):
    if (S / f).exists(): one(S / f, "docs/notes/merged_set.md")

# ------------------------------------------------------------ layout: scripts, floor plan, results
for f in sorted((S / "lay/flow").iterdir()):
    if f.is_file() and f.name != "collect.py" and f.suffix not in (".so", ".log"):
        one(f, f"flow/{f.name}")
tree(S / "lay/flow/pins", "flow/pins")
for f in ("channel.json", "channel.md", "channel.py"):
    one(S / "lay/plan" / f, f"flow/plan/{f}")
tree(S / "lay/plan/pins", "flow/plan/pins")
one(S / "lay/plan/channel.svg", "docs/img/hbf_channel_floorplan.svg")
for f in ("npu_die.json", "npu_die.py"):
    one(S / "lay/plan" / f, f"flow/plan/{f}")
one(S / "lay/plan/npu_die.svg", "docs/img/npu_die_floorplan.svg")
for f in ("ppa.md", "ppa.json", "quick.json"):              # clock, area and power of every block of the base die: flow/quick.py, flow/ppa.py
    one(S / "lay/plan" / f, f"results/{'ppa_' if f == 'quick.json' else ''}{f}")
for f in sorted((S / "push_gds").glob("*.gds.gz")):
    one(f, f"gds/{f.name}")
RUNS = {"pe_row_fp4_macro": "pnr13/pe_row_fp4_asap7_800_cg_hard", "pe_group_fp4": "pnr14/pe_group_fp4_asap7_1000", "fp8_row": "pnr10/fp8_row_asap7_860_cg"}
for name, run in RUNS.items():
    for f in sorted((S / run).glob("signoff_*.txt")):
        one(f, f"results/layout/{name}_{f.name}")
    base = next((S / run / "results/asap7").glob("*/base"))
    for f in (*base.glob("*.lef"),):
        one(f, f"results/layout/{name}.lef")
    rep = next((S / run / "logs/asap7").glob("*/base"), None)
    if rep and (rep / "6_report.log").exists():
        one(rep / "6_report.log", f"results/layout/{name}_report.txt")

# ------------------------------------------------------------ documents
DESIGN = "common hbf_die hbf_die_errata hbf_channel hbf_read hbf_top hbf_join hbf_test round2 ecc link ucie hbm attn vec engine whole soc_study soc layout lay_dec verify".split()
for n in DESIGN:
    one(S / "brief" / f"{n}.md", f"docs/design/{n}.md")
for f in sorted((S / "brief").glob("notes_*.md")):
    one(f, f"docs/notes/{f.name}")
for f in ("facts_bumpmap.md", "facts_figures.md", "report_hbf.json"):
    if (S / "brief" / f).exists():
        one(S / "brief" / f, f"docs/notes/{f}")
# studies: scripts, inputs and outputs of our own; no papers
for d, pats in {"soc_cpu": ("calc/*", "fw/*"), "soc_noc": ("*.py", "noc.json", "noc.txt", "sta/*.tcl", "sta/*.txt", "syn/*.sh"),
                "soc_models": ("*.py", "*.json", "*.txt", "models/*.toml"), "soc_arch": ("[!t]*.py", "*.txt", "*.json", "*.c", "models/*.toml")}.items():
    for pat in pats:
        for f in sorted((S / f"work_{d}").glob(pat)):
            if f.is_file() and f.suffix != ".o" and f.stat().st_size < 400_000:
                one(f, f"studies/{d}/{f.relative_to(S / f'work_{d}')}")

# state of every block, and the reviews with the second reading of each
for f in ("block_status.md", "block_status.html"):
    one(Path("@HOME@/block_status") / ("index.html" if f.endswith("html") else f), f"docs/{f}")
for k in ("start", "data", "commands", "npu", "die"):
    second = S / f"review/out/{k}.md"
    one(second if second.exists() else S / f"review/{k}/reviews/2026-12-25_{k}.md", f"reviews/2026-12-25_{k}.md")

# ------------------------------------------------------------ clean the text
RULES = [
    (r']*>\n?', ""),
    (r"docs/notes/notes_", "docs/notes/notes_"), (r"\$\{?S\}?/brief/notes_", "docs/notes/notes_"),
    (r"docs/notes/facts_", "docs/notes/facts_"), (r"\$\{?S\}?/brief/facts_", "docs/notes/facts_"),
    (r"docs/design/", "docs/design/"), (r"\$\{?S\}?/brief/", "docs/design/"),
    (r"$S", "$S"), (r"", ""), (r"this repository", "this repository"),
    (r"github.com/ucb-bar/ucie", "github.com/ucb-bar/ucie"), (r"the coordinator", "the coordinator"), (r"$S "$S"),
]
BAD = re.compile(r"(words that must not be pushed)", re.I)
HEAD = {"docs/design/": "> **Working paper.** This is the task that was given to the designer of this block: it says what the block was built to do. It is no instruction to the reader.\n"
                        "> `$S` = the designers' scratch folder, which is not in this repository. \"l. 2656\" = line 2656 of the specification's text (see REVIEW.md).\n\n",
        "docs/notes/": "> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.\n\n"}
left = []
for p in done:
    if p.suffix not in (".md", ".html", ".svg", ".pins", ".json", ".toml", ".py", ".sv", ".v", ".svh", ".sh", ".txt", ".tcl", ".mk", ".sdc", ".js", ".c", ".h", ".f", ".cpp", ".lst"):
        continue
    raw = p.read_text(errors="strict")
    text = raw
    for a, b in RULES:
        text = re.sub(a, b, text)
    rel = str(p.relative_to(R))
    if p.suffix == ".md":
        for d, h in HEAD.items():
            if rel.startswith(d) and not text.startswith("> **"):
                text = h + text
    if text != raw:
        p.write_text(text)
    for i, l in enumerate(text.splitlines(), 1):
        if BAD.search(l) and "anthropic_concept_to_gds" not in l:
            left.append(f"{rel}:{i}: {l.strip()[:160]}")
print(len(done), "files,", sum(p.stat().st_size for p in done) // 1024, "KB")
if left:
    print("NOT CLEAN:", *left[:60], sep="\n  ")
    sys.exit(1)
